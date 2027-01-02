"""Offline regression for unified entry point and binding; no network or running HA."""
import asyncio
import importlib
from pathlib import Path
import sys
import threading
import types
import unittest
from unittest.mock import patch, AsyncMock, MagicMock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def module(name,**attrs):
    m=types.ModuleType(name);m.__dict__.update(attrs);sys.modules[name]=m;return m
class Field:
    def __init__(self,key,**kwargs):self.key=key;self.default=kwargs.get("default")
class Schema:
    def __init__(self,schema):self.schema=schema
class AbortFlow(Exception):pass
class ConfigEntryError(Exception):pass
class Flow:
    def __init_subclass__(cls,**kwargs):super().__init_subclass__()
    def async_show_form(self,**kwargs):return {"type":"form",**kwargs}
    def async_show_menu(self,**kwargs):return {"type":"menu",**kwargs}
    def async_show_progress(self,**kwargs):return {"type":"progress",**kwargs}
    def async_show_progress_done(self,**kwargs):return {"type":"progress_done",**kwargs}
    def async_update_progress(self,progress):self.progress=progress
    def async_abort(self,**kwargs):return {"type":"abort",**kwargs}
    def async_create_entry(self,**kwargs):return {"type":"create",**kwargs}
    async def async_set_unique_id(self,v):self.unique_id=v
    def _abort_if_unique_id_configured(self):
        if any(e.domain==reg.DOMAIN and e.unique_id==self.unique_id for e in self.hass.config_entries.async_entries()):
            raise AbortFlow("already_configured")
    def _abort_if_unique_id_mismatch(self):
        if self.unique_id!=self._entry.unique_id:raise AbortFlow("unique_id_mismatch")
    def _get_reauth_entry(self):return self._entry
    def _get_reconfigure_entry(self):return self._entry
    def async_update_reload_and_abort(self,entry,**kwargs):return {"type":"reload",**kwargs}
    def async_update_and_abort(self,entry,**kwargs):return {"type":"update",**kwargs}
class Selector:
    def __init__(self,*args,**kwargs):pass
module("voluptuous",Required=Field,Optional=Field,Schema=Schema,In=lambda x:x)
module("homeassistant")
module("homeassistant.config_entries",ConfigFlow=Flow,ConfigFlowResult=dict,OptionsFlow=Flow,ConfigEntry=object)
module("homeassistant.const",CONF_HOST="host",CONF_USERNAME="username",CONF_PASSWORD="password")
module("homeassistant.core",callback=lambda x:x,HomeAssistant=object)
module("homeassistant.exceptions",ConfigEntryError=ConfigEntryError)
module("homeassistant.data_entry_flow",AbortFlow=AbortFlow)
module("homeassistant.helpers")
module("homeassistant.helpers.selector",TextSelector=Selector,TextSelectorConfig=dict,TextSelectorType=types.SimpleNamespace(PASSWORD="password"))

pkg="custom_components.telekom_hgw_ont"
core=importlib.import_module(pkg);reg=importlib.import_module(pkg+".registry")
probe=importlib.import_module(pkg+".probe");auth=importlib.import_module(pkg+".auth")
cfg=importlib.import_module(pkg+".config_flow")

HOST="192.168.10.1"; PIN="a"*64; NEW="b"*64
INPUT={"host":HOST,"username":"admin","password":"DummySecret"}
def sample(model="kaon_pg2380g",identifier="synthetic001",**data):
    return auth.Binding(model,identifier,{"fingerprint":PIN,**data})

class Entries:
    def __init__(self,entries=()):
        self.entries=list(entries);self.updates=[];self.reloads=[]
    def async_entries(self,domain=None):
        return [e for e in self.entries if domain is None or e.domain==domain]
    def async_update_entry(self,entry,**kw):
        self.updates.append(kw)
        for k,v in kw.items():setattr(entry,k,v)
    def async_schedule_reload(self,id):self.reloads.append(id)

def entry(model="kaon_pg2380g",identifier="synthetic001",host=HOST,domain=reg.DOMAIN,**data):
    return types.SimpleNamespace(entry_id=model,domain=domain,unique_id=identifier,data={"modem_model":model,"host":host,"username":"admin","password":"OldSecret","fingerprint":PIN,**data},options={"factory_reset_pending":True},update_listeners=())

def new_flow(entries=()):
    f=cfg.TelekomConfigFlow()
    async def executor(fn,*args):return fn(*args)
    f.hass=types.SimpleNamespace(config_entries=Entries(entries),async_add_executor_job=executor,async_create_task=asyncio.create_task,data={})
    return f

class ProbeTests(unittest.TestCase):
    def test_only_title_meta(self):
        self.assertEqual(probe.public_page(b'<title>KAON PG2390G</title>').models,{"kaon_pg2390g"})
        self.assertEqual(probe.public_page(b'<meta name="device-model" content="F@st 5655v2 AC">').models,{"sagemcom_fast5655v2"})
        self.assertEqual(probe.public_page(b'<script>["PG2380G", "CG3006"]</script>').models,set())
        self.assertFalse(probe.explicit("CG3000T"))
        self.assertEqual(probe.public_page('<title>F@st 3896</title><meta name="model" content="CG3006">').models,{"sagemcom_fast3896","kaon_cg3006"})
    def test_public_only_private_ipv4(self):
        for v in ("https://192.168.0.1","192.168.0.1:443","example.com","127.0.0.1","8.8.8.8","169.254.1.1","::1"):
            with self.assertRaises(probe.ProbeError):probe.probe(v)
        with patch.object(probe,"HTTPConnection") as conn:
            with self.assertRaises(probe.ProbeError):probe.read_public(HOST,80,"/authenticate",probe.monotonic()+1)
            conn.assert_not_called()
    def test_native_script_exact_markers(self):
        assert probe.script_model(b"LoginController anon.login Sagemcom F@st 5655v2 GPON")=={"sagemcom_fast5655v2"}
        assert not probe.script_model(b"F@st 5655v2 GPON")
    def test_pin_race(self):
        with patch.object(probe,"discover_pin",side_effect=[PIN,NEW]):
            with self.assertRaises(probe.PinChanged):probe.first_use_pin(HOST)
        with patch.object(probe,"discover_pin",side_effect=[PIN,PIN]):
            with self.assertRaises(probe.PinChanged):probe.first_use_pin(HOST,NEW)
        with patch.object(probe,"discover_pin",side_effect=[PIN,PIN]):
            self.assertEqual(probe.first_use_pin(HOST,PIN),PIN)
    def test_srp_family_marker(self):
        def read(host,port,path,deadline,pin=None):
            if port==443 and path=="/":
                return b'<meta name="CSRFtoken" content="dummy"><script src="/js/srp-min.js"></script>',PIN
            return None,PIN if port==443 else None
        with patch.object(probe,"read_public",side_effect=read):
            r=probe.probe(HOST)
        self.assertTrue(r.srp);self.assertIsNone(r.model)
    def test_conflicting_model(self):
        def read(host,port,path,deadline,pin=None):
            if port==443 and path=="/":
                return b'<title>PG2390G</title><meta name="model" content="PG2380G">',PIN
            return None,PIN if port==443 else None
        with patch.object(probe,"read_public",side_effect=read):
            self.assertTrue(probe.probe(HOST).conflict)

class FlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_initial_three_fields_and_auto_for_all_nine(self):
        for model in reg.MODELS:
            with self.subTest(model=model):
                f=new_flow()
                menu=await f.async_step_user()
                self.assertEqual(menu["menu_options"],["search","full_search","reachability","manual"])
                first=await f.async_step_manual()
                self.assertEqual({k.key for k in first["data_schema"].schema},{"host","username","password"})
                binder=AsyncMock(return_value=auth.Binding(model,"synthetic001",{"identity":PIN} if model in reg.HTTP else {"fingerprint":PIN}))
                with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({model}))),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
                    r=await f.async_step_user(INPUT)
                    if model in reg.CABLE_KAON:
                        self.assertEqual(r["step_id"],"isolated_modem");binder.assert_not_awaited()
                        no=await f.async_step_isolated_modem({"isolated":False})
                        self.assertEqual(no["errors"]["base"],"isolation_required");binder.assert_not_awaited()
                        r=await f.async_step_isolated_modem({"isolated":True})
                    self.assertEqual(r["step_id"],"customer_contact");r=await f.async_step_customer_contact({"save_customer_contact":False});self.assertEqual(r["type"],"create")
                    self.assertEqual(r["data"]["modem_model"],model)
                    self.assertEqual(r["data"]["host"],HOST)
                    binder.assert_awaited_once()
                    self.assertEqual(binder.call_args.args[1],model)
    async def test_unknown_manual_without_credential_attempt(self):
        f=new_flow();binder=AsyncMock(return_value=sample())
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset())),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
            r=await f.async_step_user(INPUT)
            self.assertEqual(r["step_id"],"choose_model");binder.assert_not_awaited()
            r=await f.async_step_choose_model({"modem_model":"kaon_pg2380g"})
            self.assertEqual(r["step_id"],"customer_contact");r=await f.async_step_customer_contact({"save_customer_contact":False});self.assertEqual(r["type"],"create");binder.assert_awaited_once()
    async def test_srp_one_family_attempt(self):
        f=new_flow();binder=AsyncMock(return_value=sample("vantiva_fga2235",serial="SYNTHETIC",mac="020000000001"))
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset(),True,PIN)),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
            r=await f.async_step_user(INPUT)
        self.assertEqual(r["step_id"],"customer_contact");r=await f.async_step_customer_contact({"save_customer_contact":False});self.assertEqual(r["data"]["modem_model"],"vantiva_fga2235")
        binder.assert_awaited_once();self.assertEqual(binder.call_args.args[1],"srp")
    async def test_conflict_blocks_authentication(self):
        f=new_flow()
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({"kaon_pg2380g","kaon_pg2390g"}))),patch.object(cfg,"authenticate",AsyncMock()) as bind:
            r=await f.async_step_user(INPUT)
        self.assertEqual(r["errors"],{"base":"wrong_model"});bind.assert_not_awaited()
    async def test_wrong_password_no_other_model_trial(self):
        f=new_flow();binder=AsyncMock(side_effect=auth.InvalidAuth())
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({"kaon_pg2380g"}))),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
            r=await f.async_step_user(INPUT)
        self.assertEqual(r["reason"],"invalid_auth");binder.assert_awaited_once()
    async def test_duplicate_legacy_blocked_before_probe(self):
        f=new_flow([entry(domain="kaon_pg2380g")])
        with patch.object(cfg,"probe") as public:
            r=await f.async_step_user(INPUT)
        self.assertEqual(r["reason"],"already_configured");public.assert_not_called()
    async def test_reauth_never_repins(self):
        e=entry();f=new_flow([e]);f._entry=e
        with patch.object(cfg,"discover_pin",return_value=NEW),patch.object(cfg,"authenticate",AsyncMock()) as bind:
            r=await f.async_step_reauth_confirm(INPUT)
        self.assertEqual(r["errors"]["base"],"certificate_changed");bind.assert_not_awaited()
    async def test_reconfigure_requires_explicit_pin_and_same_device(self):
        e=entry();f=new_flow([e]);f._entry=e
        binder=AsyncMock(return_value=auth.Binding("kaon_pg2380g","synthetic001",{"fingerprint":NEW}))
        with patch.object(cfg,"_validated_trust",AsyncMock(return_value=NEW)),patch.object(cfg,"authenticate",binder):
            r=await f.async_step_reconfigure(INPUT)
            self.assertEqual(r["step_id"],"replace_identity");binder.assert_not_awaited()
            no=await f.async_step_replace_identity({"approve":False})
            self.assertEqual(no["errors"]["base"],"confirm_required");binder.assert_not_awaited()
            yes=await f.async_step_replace_identity({"approve":True})
        self.assertEqual(yes["type"],"reload");self.assertEqual(yes["data"]["fingerprint"],NEW)
        self.assertNotIn("factory_reset_pending",yes["options"]);binder.assert_awaited_once()
    async def test_reconfigure_rejects_replaced_modem(self):
        e=entry();f=new_flow([e]);f._entry=e
        with patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",AsyncMock(return_value=sample(identifier="another123"))):
            r=await f.async_step_reconfigure(INPUT)
        self.assertEqual(r["errors"]["base"],"wrong_device");self.assertEqual(e.data["fingerprint"],PIN)
    async def test_listener_update_does_not_double_reload(self):
        e=entry();e.update_listeners=[object()];f=new_flow([e]);f._entry=e
        with patch.object(cfg,"discover_pin",return_value=PIN),patch.object(cfg,"authenticate",AsyncMock(return_value=sample())):
            r=await f.async_step_reauth_confirm(INPUT)
        self.assertEqual(r["type"],"update")

class NonblockingImportsTests(unittest.IsolatedAsyncioTestCase):
    async def test_cold_sagemcom_auth_imports_use_executor_and_session_uses_loop(self):
        loop_thread = threading.get_ident()
        imports = []
        session = object()
        async def executor(fn, *args):
            return await asyncio.to_thread(fn, *args)
        async def device_info():
            self.assertEqual(threading.get_ident(), loop_thread)
            return {"ModelName":"FAST3896_MAGYAR","ModelNumber":"FAST3896","SerialNumber":"synthetic001"}
        def client_factory(actual_session, host, user, password, fingerprint):
            self.assertEqual(threading.get_ident(), loop_thread)
            self.assertIs(actual_session, session)
            self.assertEqual((host, user, password, fingerprint),(HOST,"admin","DummySecret",PIN))
            return types.SimpleNamespace(async_get_device_info=device_info)
        def resolve_adapter(model, name):
            self.assertNotEqual(threading.get_ident(), loop_thread)
            imports.append(("adapter",model,name))
            return types.SimpleNamespace(Fast3896Client=client_factory,SagemcomAuthError=ValueError,SagemcomError=RuntimeError)
        def get_session(hass):
            self.assertEqual(threading.get_ident(), loop_thread)
            return session
        def resolve_helper(name):
            self.assertNotEqual(threading.get_ident(), loop_thread)
            imports.append(("helper",name))
            return types.SimpleNamespace(async_get_clientsession=get_session)
        hass=types.SimpleNamespace(async_add_executor_job=executor)
        with patch.object(auth,"adapter",side_effect=resolve_adapter),patch.object(auth,"import_module",side_effect=resolve_helper):
            result=await auth.authenticate(hass,"sagemcom_fast3896",HOST,"admin","DummySecret",PIN)
        self.assertEqual(result.identifier,"synthetic001")
        self.assertEqual(imports,[("adapter","sagemcom_fast3896","api"),("helper","homeassistant.helpers.aiohttp_client")])

    async def test_dashboard_and_optional_cleanup_imports_use_executor(self):
        loop_thread = threading.get_ident()
        imports = []
        lifecycle = []
        async def executor(fn,*args):
            return await asyncio.to_thread(fn,*args)
        async def setup(hass,e):
            self.assertEqual(threading.get_ident(),loop_thread)
            lifecycle.append("setup")
            return True
        async def unload(hass,e):
            self.assertEqual(threading.get_ident(),loop_thread)
            lifecycle.append("unload")
            return True
        async def add(hass,e):
            self.assertEqual(threading.get_ident(),loop_thread)
            lifecycle.append("panel_add")
        def remove(hass,e):
            self.assertEqual(threading.get_ident(),loop_thread)
            lifecycle.append("panel_remove")
        async def purge(hass,identifier):
            self.assertEqual(threading.get_ident(),loop_thread)
            lifecycle.append("purge")
        handler=types.SimpleNamespace(async_setup_entry=setup,async_unload_entry=unload)
        def resolve_runtime(model):
            self.assertNotEqual(threading.get_ident(),loop_thread)
            imports.append(("runtime",model))
            return handler
        def resolve_adapter(model):
            self.assertNotEqual(threading.get_ident(),loop_thread)
            imports.append(("adapter",model))
            return handler
        def resolve_optional(name):
            self.assertNotEqual(threading.get_ident(),loop_thread)
            imports.append(("optional",name))
            if name==pkg+".dashboard":
                return types.SimpleNamespace(async_add_entry=add,async_remove_entry=remove)
            self.assertEqual(name,pkg+".fault_report")
            return types.SimpleNamespace(purge_contact=purge)
        e=entry("kaon_pg2390g")
        hass=new_flow().hass
        hass.async_add_executor_job=executor
        with patch.object(core,"load_runtime",side_effect=resolve_runtime),patch.object(core,"adapter",side_effect=resolve_adapter),patch.object(core,"import_module",side_effect=resolve_optional):
            self.assertTrue(await core.async_setup_entry(hass,e))
            self.assertTrue(await core.async_unload_entry(hass,e))
            await core.async_remove_entry(hass,e)
        self.assertEqual(lifecycle,["setup","panel_add","unload","panel_remove","purge"])
        self.assertEqual(imports,[("runtime","kaon_pg2390g"),("optional",pkg+".dashboard"),("adapter","kaon_pg2390g"),("optional",pkg+".dashboard"),("optional",pkg+".fault_report")])

    async def test_optional_module_import_failure_does_not_break_monitoring_or_unload(self):
        handler=types.SimpleNamespace(async_setup_entry=AsyncMock(return_value=True),async_unload_entry=AsyncMock(return_value=True))
        hass=new_flow().hass
        e=entry("kaon_pg2390g")
        with patch.object(core,"load_runtime",return_value=handler),patch.object(core,"adapter",return_value=handler),patch.object(core,"import_module",side_effect=ImportError("synthetic")), self.assertLogs(core.__name__,level="WARNING") as log:
            self.assertTrue(await core.async_setup_entry(hass,e))
            self.assertTrue(await core.async_unload_entry(hass,e))
            await core.async_remove_entry(hass,e)
        self.assertEqual(len(log.output),3)
        handler.async_setup_entry.assert_awaited_once_with(hass,e)
        handler.async_unload_entry.assert_awaited_once_with(hass,e)


class DispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_reset_word_before_model_dispatch(self):
        class Options(Flow):
            async def async_step_factory_reset(self,user_input=None):
                if user_input is not None:return {"submitted":True}
                return self.async_show_form(step_id="factory_reset",data_schema=cfg.vol.Schema({cfg.vol.Required("ack"):bool}))
        for model in cfg.OPTIONS:
            flow=cfg._namespaced_options(Options,model)()
            for word in (None,"reset","RESET "):
                form=await flow.async_step_factory_reset({"ack":True,"reset_word":word})
                self.assertIn("reset_word",form["errors"])
                self.assertIn("reset_word",{k.key for k in form["data_schema"].schema})
            self.assertTrue((await flow.async_step_factory_reset({"ack":True,"reset_word":"RESET"}))["submitted"])

    async def test_setup_unload_per_entry(self):
        a,b=entry("kaon_pg2380g"),entry("technicolor_fga2233",identifier="another001",host="192.168.10.2")
        handlers={e.data["modem_model"]:types.SimpleNamespace(async_setup_entry=AsyncMock(return_value=True),async_unload_entry=AsyncMock(return_value=True)) for e in (a,b)}
        sidebar=types.SimpleNamespace(async_add_entry=AsyncMock(),async_remove_entry=MagicMock())
        original=[dict(e.data) for e in (a,b)]
        with patch.dict(sys.modules,{pkg+".dashboard":sidebar}),patch.object(core,"load_runtime",side_effect=lambda m:handlers[m]),patch.object(core,"adapter",side_effect=lambda m:handlers[m]):
            hass=new_flow().hass
            for e in (a,b):
                self.assertTrue(await core.async_setup_entry(hass,e))
                self.assertTrue(await core.async_unload_entry(hass,e))
        self.assertEqual(sidebar.async_add_entry.await_count,2)
        self.assertEqual(sidebar.async_remove_entry.call_count,2)
        self.assertEqual([dict(e.data) for e in (a,b)],original)
        for e in (a,b):
            handlers[e.data["modem_model"]].async_setup_entry.assert_awaited_once()
            self.assertIs(handlers[e.data["modem_model"]].async_setup_entry.call_args.args[1],e)
    async def test_platform_restricted_per_capability(self):
        e=entry(); handler=types.SimpleNamespace(async_setup_entry=AsyncMock())
        platform_module=importlib.import_module(pkg+".sensor")
        with patch.object(reg,"model_platforms",return_value=["sensor","switch"]),patch.object(reg,"adapter",return_value=handler) as a:
            await platform_module.async_setup_entry(object(),e,lambda x:None)
            a.assert_called_once_with("kaon_pg2380g","sensor")
            with self.assertRaises(ValueError):await reg.setup_platform("button",object(),e,lambda x:None)
    async def test_invalid_model_fails_before_network(self):
        with patch.object(core,"adapter") as a:
            with self.assertRaises(ConfigEntryError):await core.async_setup_entry(object(),entry("unknown"))
            a.assert_not_called()
    async def test_namespaced_options_menu_and_form(self):
        class ModelOptions(Flow):
            async def async_step_init(self,inp=None):return self.async_show_menu(step_id="init",menu_options=["wifi"])
            async def async_step_wifi(self,inp=None):return self.async_show_form(step_id="wifi",errors={"base":"confirm_required"})
        f=cfg._namespaced_options(ModelOptions,"kaon_pg2380g")()
        menu=await f.async_step_init()
        self.assertEqual(menu["step_id"],"kaon_pg2380g__init")
        self.assertEqual(menu["menu_options"],["kaon_pg2380g__wifi"])
        form=await getattr(f,"async_step_"+menu["menu_options"][0])()
        self.assertEqual(form["step_id"],"kaon_pg2380g__wifi")
        self.assertEqual(form["errors"]["base"],"kaon_pg2380g__confirm_required")
    async def test_option_reconnect_rejects_wrong_device(self):
        class ModelOptions(Flow):pass
        e=entry();f=cfg._namespaced_options(ModelOptions,"kaon_pg2380g")()
        f.config_entry=e;f.hass=new_flow([e]).hass
        with patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",AsyncMock(return_value=sample(identifier="different002"))):
            r=await f.async_step_reconnect(INPUT)
        self.assertEqual(r["reason"],"kaon_pg2380g__reconnect_failed")
        self.assertFalse(f.hass.config_entries.updates)

class BindingTests(unittest.TestCase):
    def test_mac_and_saved_binding_exact(self):
        e=entry(mac="020000000001")
        self.assertTrue(auth.same_binding(sample(mac="020000000001"),e))
        self.assertFalse(auth.same_binding(sample(mac="020000000002"),e))
        self.assertFalse(auth.same_binding(sample("kaon_pg2390g",mac="020000000001"),e))
        with self.assertRaises(auth.BindingError):auth._identifier("00000000")
    def test_srp_shared_single_login_exact_identity(self):
        class AE(Exception):pass
        class OE(Exception):pass
        client=MagicMock()
        client._request.return_value="synthetic html"
        api=types.SimpleNamespace(FGA2233Client=MagicMock(return_value=client),SYSTEM="/modals/system-info-modal.lp",AuthenticationError=AE,OntError=OE)
        parser=types.SimpleNamespace(_pairs=lambda *a:{"model":"FGA2233","serial":"SYNTHETIC01","mac":"02:00:00:00:00:01"})
        with patch.object(auth,"adapter",side_effect=lambda m,sub:api if sub=="api" else parser):
            binding=auth._sync_bind("srp",HOST,"admin","DummySecret",PIN)
        self.assertEqual(binding.model,"technicolor_fga2233");self.assertEqual(binding.identifier,"synthetic01")
        client.login.assert_called_once();client._request.assert_called_once();client.logout.assert_called_once()
    def test_srp_rejects_model_conflict_no_second_login(self):
        class AE(Exception):pass
        class OE(Exception):pass
        client=MagicMock()
        api=types.SimpleNamespace(FGA2233Client=MagicMock(return_value=client),SYSTEM="dummy",AuthenticationError=AE,OntError=OE)
        parser=types.SimpleNamespace(_pairs=lambda *a:{"model":"FGA2235","serial":"SYNTHETIC01","mac":"02:00:00:00:00:01"})
        with patch.object(auth,"adapter",side_effect=lambda m,sub:api if sub=="api" else parser):
            with self.assertRaises(auth.WrongModel):auth._sync_bind("technicolor_fga2233",HOST,"admin","DummySecret",PIN)
        client.login.assert_called_once();client.logout.assert_called_once()

if __name__=="__main__":unittest.main()


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def adapters(*addresses,enabled=True):
        return [{"name":"eth0","enabled":enabled,"default":True,"ipv4":[{"address":address,"network_prefix":prefix} for address,prefix in addresses]}]
    def test_candidate_scope_and_bridge_management(self):
        d=importlib.import_module(pkg+".discovery")
        a=self.adapters(("192.168.10.5",24))
        self.assertEqual(d.candidate_hosts(a,[("eth0","192.168.10.254")]),
            ("192.168.10.254","192.168.0.1","192.168.1.1","192.168.100.1","192.168.0.254","192.168.1.254"))
        self.assertEqual(d.candidate_hosts(a,[("other","192.168.10.254"),("eth0","8.8.8.8")]),())
        self.assertEqual(d.candidate_hosts(self.adapters(("192.168.1.5",24))),
            ("192.168.1.1","192.168.1.254"))
        self.assertEqual(d.candidate_hosts(self.adapters(("192.168.1.254",24)),excluded=["192.168.1.1"]),())
        self.assertEqual(d.candidate_hosts(self.adapters(("192.168.1.6",24),enabled=False)),())
        self.assertEqual(d.candidate_hosts(self.adapters(("192.168.1.2",30)),[("eth0","192.168.1.3")]),("192.168.1.1",))
    def test_unique_source_and_conservative_fallback(self):
        d=importlib.import_module(pkg+".discovery")
        a=self.adapters(("192.168.1.5",24))
        b={"name":"wlan0","enabled":True,"ipv4":[{"address":"192.168.0.5","network_prefix":24}]}
        bound=d.candidate_bindings(a+[b],[("eth0","192.168.1.1")])
        self.assertEqual(next(iter(bound.items())),("192.168.1.1","192.168.1.5"))
        self.assertEqual(bound["192.168.0.1"],"192.168.0.5")
        self.assertEqual(bound["192.168.100.1"],"192.168.1.5")
        overlap={"name":"wlan0","enabled":True,"ipv4":[{"address":"192.168.1.6","network_prefix":24}]}
        self.assertEqual(d.candidate_bindings(a+[overlap],[("eth0","192.168.1.1")]),{})
        self.assertEqual(d.candidate_bindings(self.adapters(("192.168.1.5",24),("192.168.1.6",24)),[("eth0","192.168.1.1")]),{})
        self.assertEqual(d.candidate_bindings(a,[("wrong","192.168.1.1")]),{"192.168.1.1":"192.168.1.5","192.168.1.254":"192.168.1.5"})

    async def test_quick_strict_positive_and_family(self):
        d=importlib.import_module(pkg+".discovery")
        m=types.ModuleType("homeassistant.components")
        m.network=types.SimpleNamespace(async_get_adapters=AsyncMock(return_value=self.adapters(("192.168.10.5",24))))
        replies={"192.168.10.254":probe.Evidence(frozenset({"kaon_pg2380g"}),False,None),
                 "192.168.0.1":probe.Evidence(frozenset({"unsupported"}),False,PIN),
                 "192.168.1.1":probe.Evidence(frozenset(),True,PIN),
                 "192.168.100.1":probe.Evidence(frozenset({"kaon_pg2390g"}),True,PIN),
                 "192.168.0.254":probe.Evidence(frozenset({"sagemcom_fast5670"}),False,None),
                 "192.168.1.254":probe.Evidence(frozenset({"kaon_pg2390g"}),False,"not-pin")}
        with patch.dict(sys.modules,{"homeassistant.components":m}),patch.object(d,"local_routes",return_value=[("eth0","192.168.10.254")]),patch.object(d,"probe",side_effect=lambda host,source_address:replies[host]) as native:
            found=await d.discover(new_flow().hass)
        self.assertEqual(list(found),["192.168.1.1","192.168.0.254"])
        self.assertIsNone(found["192.168.1.1"].model);self.assertTrue(found["192.168.1.1"].srp)
        self.assertTrue(all(call.kwargs=={"source_address":"192.168.10.5"} for call in native.call_args_list))

    def test_kernel_route_parser(self):
        d=importlib.import_module(pkg+".discovery")
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"routes"
            p.write_text("Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\neth0 00000000 FE0AA8C0 0003 0 0 10 00000000 0 0 0\neth0 00000000 08080808 0003 0 0 20 00000000 0 0 0\neth1 00000000 0101A8C0 0001 0 0 1 00000000 0 0 0\n")
            self.assertEqual(d.local_routes(p),[("eth0","192.168.10.254")])
    async def test_native_candidate_filter_and_exclusion(self):
        d=importlib.import_module(pkg+".discovery")
        network=types.SimpleNamespace(async_get_adapters=AsyncMock(return_value=self.adapters(("192.168.10.5",24))))
        components=types.ModuleType("homeassistant.components");components.network=network
        def public(host,*,source_address):
            self.assertEqual(source_address,"192.168.10.5")
            if host=="192.168.1.1":return probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)
            if host=="192.168.1.254":return probe.Evidence(frozenset(),True,PIN)
            if host=="192.168.0.1":return probe.Evidence(frozenset({"kaon_pg2380g","kaon_pg2390g"}),False,PIN)
            if host=="192.168.0.254":raise probe.ProbeError()
            return probe.Evidence(frozenset(),False,PIN)
        with patch.dict(sys.modules,{"homeassistant.components":components}),patch.object(d,"local_routes",return_value=[("eth0","192.168.10.254")]),patch.object(d,"probe",side_effect=public) as native:
            found=await d.discover(new_flow().hass,excluded=["192.168.100.1"])
        self.assertEqual(list(found),["192.168.1.1","192.168.1.254"])
        self.assertEqual({arg.args[0] for arg in native.call_args_list},{"192.168.10.254","192.168.0.1","192.168.1.1","192.168.0.254","192.168.1.254"})
    async def test_no_search_on_open_or_manual(self):
        f=new_flow()
        with patch.object(cfg,"discover",AsyncMock()) as search:
            menu=await f.async_step_user()
            self.assertEqual(menu["menu_options"],["search","full_search","reachability","manual"])
            manual=await f.async_step_manual()
            self.assertEqual(manual["step_id"],"manual")
            search.assert_not_awaited()
    async def test_zero_search_results_have_manual_and_retry(self):
        f=new_flow()
        with patch.object(cfg,"discover",AsyncMock(return_value={})) as search,patch.object(cfg,"authenticate",AsyncMock()) as bind:
            r=await f.async_step_search()
            self.assertEqual(r["step_id"],"discovery_empty")
            self.assertEqual(r["menu_options"],["manual","search","full_search","reachability"])
            search.assert_awaited_once();bind.assert_not_awaited()
    async def test_multiple_candidates_no_login_until_selected_and_credentials(self):
        f=new_flow()
        matches={"192.168.1.1":probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN),
                 "192.168.1.254":probe.Evidence(frozenset(),True,PIN)}
        binder=AsyncMock(return_value=sample("vantiva_fga2235"))
        with patch.object(cfg,"discover",AsyncMock(return_value=matches)),patch.object(cfg,"probe",return_value=matches["192.168.1.254"]) as public,patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
            r=await f.async_step_search()
            self.assertEqual(r["step_id"],"discovery_results")
            self.assertEqual(r["description_placeholders"]["count"],"2")
            invalid=await f.async_step_discovery_results({"discovery_host":"192.168.10.9"})
            self.assertEqual(invalid["errors"]["base"],"cannot_connect")
            r=await f.async_step_discovery_results({"discovery_host":"192.168.1.254"})
            self.assertEqual(r["step_id"],"discovery_credentials")
            self.assertEqual({k.key for k in r["data_schema"].schema},{"username","password"})
            binder.assert_not_awaited();public.assert_not_called()
            r=await f.async_step_discovery_credentials({"host":"192.168.99.99","username":"admin","password":"DummySecret"})
            self.assertEqual(r["step_id"],"customer_contact");r=await f.async_step_customer_contact({"save_customer_contact":False});self.assertEqual(r["type"],"create")
            self.assertEqual(r["data"]["host"],"192.168.1.254")
            self.assertEqual(binder.call_args.args[1:3],("srp","192.168.1.254"))
    async def test_changed_public_identity_and_certificate_never_login(self):
        a=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)
        for replacement,error in [(probe.Evidence(frozenset({"kaon_pg2390g"}),False,PIN),"wrong_model"),(probe.Evidence(frozenset({"kaon_pg2380g"}),False,NEW),"certificate_changed"),(probe.Evidence(frozenset(),False,PIN),"wrong_model")]:
            f=new_flow()
            with patch.object(cfg,"discover",AsyncMock(return_value={HOST:a})),patch.object(cfg,"probe",return_value=replacement),patch.object(cfg,"authenticate",AsyncMock()) as bind:
                await f.async_step_search();await f.async_step_discovery_results({"discovery_host":HOST})
                r=await f.async_step_discovery_credentials(INPUT)
                self.assertEqual(r["errors"]["base"],error);bind.assert_not_awaited()
    async def test_discovered_kaon_cable_retains_isolation_confirmation(self):
        f=new_flow();a=probe.Evidence(frozenset({"kaon_cg3000"}),False,PIN);binder=AsyncMock(return_value=sample("kaon_cg3000"))
        with patch.object(cfg,"discover",AsyncMock(return_value={HOST:a})),patch.object(cfg,"probe",return_value=a),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
            await f.async_step_search();await f.async_step_discovery_results({"discovery_host":HOST})
            r=await f.async_step_discovery_credentials(INPUT)
            self.assertEqual(r["step_id"],"isolated_modem");binder.assert_not_awaited()
            r=await f.async_step_isolated_modem({"isolated":True})
            self.assertEqual(r["step_id"],"customer_contact");r=await f.async_step_customer_contact({"save_customer_contact":False});self.assertEqual(r["type"],"create");binder.assert_awaited_once()

    async def test_timeout_budget_and_cancel_pending_probes(self):
        d=importlib.import_module(pkg+".discovery")
        network=types.SimpleNamespace(async_get_adapters=AsyncMock(return_value=self.adapters(("192.168.10.5",24))))
        components=types.ModuleType("homeassistant.components");components.network=network
        cancelled=[]
        async def executor(fn,*args):
            if fn is d.local_routes:return [("eth0","192.168.10.254")]
            try:await asyncio.sleep(60)
            finally:cancelled.append(fn.args[0])
        h=new_flow().hass;h.async_add_executor_job=executor
        with patch.dict(sys.modules,{"homeassistant.components":components}),patch.object(d,"PROBE_TIMEOUT",0.01):
            r=await asyncio.wait_for(d.discover(h),timeout=1)
        self.assertEqual(r,{})
        self.assertEqual(len(cancelled),6)

    async def test_already_configured_not_probed_and_late_duplicate_blocks(self):
        first=entry(host=HOST)
        f=new_flow([first]);a=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)
        with patch.object(cfg,"discover",AsyncMock(return_value={})) as search:
            await f.async_step_search()
            self.assertEqual(search.call_args.args[1],{HOST})
        f=new_flow()
        with patch.object(cfg,"discover",AsyncMock(return_value={HOST:a})),patch.object(cfg,"authenticate",AsyncMock()) as binder,patch.object(cfg,"probe") as public:
            await f.async_step_search()
            f.hass.config_entries.entries.append(first)
            r=await f.async_step_discovery_results({"discovery_host":HOST})
            self.assertEqual(r["reason"],"already_configured")
            binder.assert_not_awaited();public.assert_not_called()

    async def test_one_candidate_manual_fallback_no_auth(self):
        f=new_flow();a=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)
        with patch.object(cfg,"discover",AsyncMock(return_value={HOST:a})),patch.object(cfg,"authenticate",AsyncMock()) as binder:
            r=await f.async_step_search()
            self.assertEqual(r["description_placeholders"]["count"],"1")
            r=await f.async_step_discovery_results({"discovery_host":"manual"})
            self.assertEqual(r["step_id"],"manual");binder.assert_not_awaited()

class PublicRequestContract(unittest.TestCase):
    def test_native_public_probe_never_sends_secret_or_follows_redirect(self):
        res=MagicMock()
        res.status=307;res.getheader.side_effect=lambda key,default=None:"https://example.com/unsafe" if key=="Location" else default
        conn=MagicMock();conn.getresponse.return_value=res
        with patch.object(probe,"HTTPConnection",return_value=conn) as create:
            body,observed=probe.read_public(HOST,80,"/",probe.monotonic()+1)
        self.assertIsNone(body);self.assertIsNone(observed)
        create.assert_called_once()
        conn.request.assert_called_once_with("GET","/",headers={"Accept-Encoding":"identity","Connection":"close"})
        self.assertNotIn("Authorization",str(conn.request.call_args))
        self.assertNotIn("Cookie",str(conn.request.call_args))


class InitialSupportTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_setup_without_entry_has_safe_stage_and_code(self):
        f=new_flow()
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)),patch.object(cfg,"_validated_trust",AsyncMock(side_effect=probe.ProbeError("password=SECRET host=192.0.2.10","refused"))),patch.object(cfg,"authenticate",AsyncMock()) as bind:
            with self.assertLogs(pkg+".support",level="WARNING") as logs:
                r=await f.async_step_manual(INPUT)
            self.assertEqual(r["reason"],"connection_refused");bind.assert_not_awaited()
        self.assertEqual(f.hass.config_entries.async_entries(),[])
        text=" ".join(logs.output)
        self.assertIn("HGW-102",text);self.assertIn("stage=trust",text)
        for secret in ("SECRET","192.0.2.10","DummySecret",HOST,PIN):self.assertNotIn(secret,text)
    async def test_auth_failure_stage_and_safe_native_reason(self):
        f=new_flow()
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",AsyncMock(side_effect=auth.InvalidAuth("PRIVATE TOKEN"))):
            with self.assertLogs(pkg+".support",level="WARNING") as logs:r=await f.async_step_manual(INPUT)
        self.assertEqual(r["reason"],"invalid_auth")
        self.assertIn("HGW-107",logs.output[0]);self.assertIn("stage=authentication",logs.output[0]);self.assertNotIn("PRIVATE TOKEN",logs.output[0])
    async def test_public_probe_all_unreachable_logs_before_manual_selection(self):
        f=new_flow()
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset(),False,None,"unreachable")):
            with self.assertLogs(pkg+".support",level="WARNING") as logs:r=await f.async_step_manual(INPUT)
        self.assertEqual(r["step_id"],"choose_model");self.assertIn("HGW-103",logs.output[0]);self.assertIn("stage=public_probe",logs.output[0])
    async def test_native_public_request_errors_never_copy_messages(self):
        import errno
        for exc,reason in [(TimeoutError("secret"),"timeout"),(ConnectionRefusedError("secret"),"refused"),(OSError(errno.EHOSTUNREACH,"secret"),"unreachable")]:
            with patch.object(probe,"HTTPConnection") as ctor:
                ctor.return_value.connect.side_effect=exc
                with self.assertRaises(probe.ProbeError) as caught:probe.read_public(HOST,80,"/",probe.monotonic()+1)
            self.assertEqual(caught.exception.support_reason,reason);self.assertNotIn("secret",str(caught.exception))

class CustomerSetupTests(unittest.IsolatedAsyncioTestCase):
    async def test_optional_save_and_skip(self):
        for consent in (False,True):
            f=new_flow()
            with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({"kaon_pg2380g"}))),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",AsyncMock(return_value=sample())) as authmock,patch.object(cfg,"save_contact",AsyncMock()) as store,patch.object(cfg,"dismiss_contact",AsyncMock()) as dismiss:
                r=await f.async_step_user(INPUT)
                self.assertEqual(r["step_id"],"customer_contact")
                store.assert_not_awaited()
                r=await f.async_step_customer_contact({"save_customer_contact":consent,"mt_id":"EXAMPLE-MT","name":"Example Person"})
                self.assertEqual(r["type"],"create")
                self.assertNotIn("Example",str(r));self.assertNotIn("EXAMPLE-MT",str(r))
                authmock.assert_awaited_once()
                if consent:
                    store.assert_awaited_once_with(f.hass,"synthetic001",{"mt_id":"EXAMPLE-MT","name":"Example Person"});dismiss.assert_not_awaited()
                else:
                    store.assert_not_awaited();dismiss.assert_awaited_once_with(f.hass,"synthetic001")
    async def test_invalid_or_failed_storage_can_skip_without_second_auth(self):
        f=new_flow()
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({"kaon_pg2380g"}))),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",AsyncMock(return_value=sample())) as authmock,patch.object(cfg,"save_contact",AsyncMock(side_effect=RuntimeError("PII-SAMPLE"))) as store:
            await f.async_step_user(INPUT)
            r=await f.async_step_customer_contact({"save_customer_contact":True,"email":"bad\nheader"})
            self.assertEqual(r["errors"],{"base":"invalid_customer_contact"});store.assert_not_awaited()
            r=await f.async_step_customer_contact({"save_customer_contact":True,"name":"PII-SAMPLE"})
            self.assertEqual(r["errors"],{"base":"customer_storage_failed"});self.assertNotIn("PII-SAMPLE",str(r))
            r=await f.async_step_customer_contact({"save_customer_contact":False})
            self.assertEqual(r["type"],"create");authmock.assert_awaited_once()

class FullDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def _d(self):
        return importlib.import_module(pkg+".full_discovery")

    def adapt(self, name, addr, prefix, enabled=True):
        return {"name":name,"enabled":enabled,"ipv4":[{"address":addr,"network_prefix":prefix}]}

    def test_scoped_networks_arbitrary_private_range_and_slice(self):
        d=self._d()
        metadata=[self.adapt("eth0","10.0.5.19",16),self.adapt("wlan0","192.168.50.10",24),
                  self.adapt("vlan","172.16.8.6",29),self.adapt("public","8.8.8.8",24),
                  self.adapt("disabled","192.168.22.7",24,False),self.adapt("wide","10.0.0.1",1,False),
                  self.adapt("invalid","192.168.9.4",True),self.adapt("linklocal","169.254.1.1",16),
                  self.adapt("loop","127.0.0.1",8),self.adapt("p2p","192.168.90.4",31)]
        networks=d.local_subnets(metadata)
        self.assertEqual(set(networks),{"10.0.5.0/24","192.168.50.0/24","172.16.8.0/29"})
        self.assertIn("10.0.0.0/16",networks["10.0.5.0/24"].label)
        selected,hosts=d.scoped_targets(metadata,"10.0.5.0/24",{"10.0.5.1"})
        self.assertEqual(selected.source,"10.0.5.19");self.assertEqual(len(hosts),252)
        self.assertNotIn("10.0.5.19",hosts);self.assertNotIn("10.0.5.1",hosts)
        self.assertNotIn("10.0.5.0",hosts);self.assertNotIn("10.0.5.255",hosts)
        self.assertTrue(all(h.startswith("10.0.5.") for h in hosts))
        for selection in ("10.0.0.0/16","10.0.6.0/24","8.8.8.0/24","192.168.22.0/24","192.168.50.10","192.168.50.0/16",None):
            self.assertEqual(d.scoped_targets(metadata,selection),(None,()))
        self.assertEqual(len(d.scoped_targets(metadata,"172.16.8.0/29")[1]),5)
        self.assertEqual(d.local_subnets([self.adapt("a","10.1.3.5",8),self.adapt("b","10.1.3.6",24)]),{})
        self.assertEqual(d.local_subnets([self.adapt("a","10.1.3.5",1)]),{})
        self.assertEqual(d.local_subnets([self.adapt("a","192.168.4.0",24)]),{})

    def test_gateway_first_only_in_selected_scope(self):
        d=self._d();metadata=[self.adapt("e","10.0.5.19",24)]
        _,baseline=d.scoped_targets(metadata,"10.0.5.0/24",{"10.0.5.1"})
        _,ordered=d.scoped_targets(metadata,"10.0.5.0/24",{"10.0.5.1"},[("e","10.0.5.254"),("wrong","10.0.5.220"),("e","10.0.5.1"),("e","192.168.100.1")])
        self.assertEqual(ordered[0],"10.0.5.254");self.assertEqual(set(ordered),set(baseline));self.assertEqual(ordered[1:],baseline[:-1])

    def test_reachability_source_bound_and_allowed_ports_only(self):
        d=self._d();from unittest.mock import call
        with patch.object(d.socket,"socket") as sock:
            conn=sock.return_value.__enter__.return_value
            conn.connect.side_effect=[None,ConnectionRefusedError()]
            self.assertEqual(d._reachable("10.0.5.22","10.0.5.19",d.monotonic()+2),(443,))
            self.assertEqual(conn.bind.call_args_list,[call(("10.0.5.19",0)),call(("10.0.5.19",0))])
            self.assertEqual(conn.connect.call_args_list,[call(("10.0.5.22",443)),call(("10.0.5.22",80))])
            self.assertEqual(d._reachable("8.8.8.8","10.0.5.19",d.monotonic()+2),())
            self.assertEqual(conn.connect.call_count,2)

    def test_only_exact_positive_native_model_evidence(self):
        d=self._d()
        selected=d.local_subnets([self.adapt("e","10.0.5.19",24)])["10.0.5.0/24"]
        deadline=d.monotonic()+3
        with patch.object(d,"_reachable",return_value=(443,)) as reachable,patch.object(d,"probe") as native:
            for reply,expected in [(probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN),True),
                                   (probe.Evidence(frozenset(),True,PIN),True),
                                   (probe.Evidence(frozenset({"unknown-device"}),False,PIN),False),
                                   (probe.Evidence(frozenset({"kaon_pg2380g","kaon_pg2390g"}),False,PIN),False),
                                   (probe.Evidence(frozenset({"kaon_pg2380g"}),True,PIN),False),
                                   (probe.Evidence(frozenset(),False,PIN),False)]:
                native.return_value=reply
                result=d._check_host("10.0.5.22",selected,deadline)
                self.assertEqual(result is reply,expected)
                self.assertEqual(native.call_args.args,("10.0.5.22",))
                self.assertEqual(set(native.call_args.kwargs),{"source_address","ports","deadline"})
                self.assertEqual(native.call_args.kwargs["source_address"],"10.0.5.19")
            reachable.reset_mock();native.reset_mock()
            for host in ("8.8.8.8","10.0.6.1","10.0.5.0","10.0.5.255","10.0.5.19"):
                self.assertIsNone(d._check_host(host,selected,deadline))
            self.assertIsNone(d._check_host("10.0.5.22",selected,d.monotonic()-1))
            reachable.assert_not_called();native.assert_not_called()

    def test_public_probe_uses_source_binding_and_only_known_paths(self):
        with patch.object(probe,"HTTPSConnection") as https:
            conn=https.return_value
            conn.sock.getpeercert.return_value=b"synthetic"
            res=conn.getresponse.return_value
            res.status=200;res.getheader.return_value="identity";res.read1.side_effect=[b"<title>KAON PG2390G</title>",b""]
            body,_=probe.read_public("10.0.5.22",443,"/",probe.monotonic()+2,source_address="10.0.5.19")
            self.assertIn(b"PG2390G",body)
            self.assertEqual(https.call_args.kwargs["source_address"],("10.0.5.19",0))
            self.assertEqual(conn.request.call_args.args,("GET","/"))
            self.assertEqual(conn.request.call_args.kwargs["headers"],{"Accept-Encoding":"identity","Connection":"close"})
            with self.assertRaises(probe.ProbeError):
                probe.read_public("10.0.5.22",443,"/authenticate",probe.monotonic()+2,source_address="10.0.5.19")
            with self.assertRaises(probe.ProbeError):
                probe.read_public("10.0.5.22",443,"/",probe.monotonic()+2,source_address="8.8.8.8")
            self.assertEqual(conn.request.call_count,1)

    async def test_full_scan_concurrency_exclusion_and_progress(self):
        d=self._d();h=new_flow().hass;metadata=[self.adapt("e","10.0.5.19",24)]
        running=0;peak=0;seen=[];progress=[]
        async def executor(fn,host=None,selected=None,deadline=None):
            if fn is d.local_routes:return [("e","10.0.5.254")]
            nonlocal running,peak
            self.assertIs(fn,d._check_host)
            self.assertEqual(selected.source,"10.0.5.19")
            seen.append(host);running+=1;peak=max(peak,running)
            try:
                await asyncio.sleep(.0001)
                if host=="10.0.5.22":return probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)
                if host=="10.0.5.23":return probe.Evidence(frozenset(),True,PIN)
                if host=="10.0.5.24":return probe.Evidence(frozenset({"unverified"}),False,PIN)
                return None
            finally:running-=1
        h.async_add_executor_job=executor
        with patch.object(d,"adapters",AsyncMock(return_value=metadata)):
            result=await d.full_scan(h,"10.0.5.0/24",{"10.0.5.1"},progress=progress.append)
        self.assertEqual(result.status,"complete");self.assertEqual(result.total,252);self.assertEqual(result.checked,252)
        self.assertEqual(list(result.matches),["10.0.5.22","10.0.5.23"])
        self.assertLessEqual(peak,d.WORKERS);self.assertEqual(len(seen),len(set(seen)))
        self.assertNotIn("10.0.5.19",seen);self.assertNotIn("10.0.5.1",seen)
        self.assertEqual(progress[-1],1);self.assertLessEqual(len(progress),22);self.assertEqual(seen[0],"10.0.5.254")

    async def test_timeout_partial_and_second_scan_busy(self):
        d=self._d();h=new_flow().hass;metadata=[self.adapt("e","10.0.5.19",24)]
        gate=asyncio.Event();seen=[];cancelled=[]
        async def executor(fn,host=None,selected=None,deadline=None):
            if fn is d.local_routes:return []
            seen.append(host)
            if host=="10.0.5.1":return probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)
            gate.set()
            try:await asyncio.sleep(10)
            finally:cancelled.append(host)
        h.async_add_executor_job=executor
        with patch.object(d,"adapters",AsyncMock(return_value=metadata)),patch.object(d,"FULL_SCAN_TIMEOUT",0.05):
            task=asyncio.create_task(d.full_scan(h,"10.0.5.0/24"))
            await asyncio.wait_for(gate.wait(),.2)
            busy=await d.full_scan(h,"10.0.5.0/24")
            result=await asyncio.wait_for(task,.5)
        self.assertEqual(busy.status,"busy")
        self.assertEqual(result.status,"timeout");self.assertEqual(result.checked,1)
        self.assertEqual(list(result.matches),["10.0.5.1"])
        self.assertLessEqual(len(seen),d.WORKERS+1)
        self.assertEqual(len(cancelled),len(seen)-1)
        self.assertFalse(h.data[d.LOCK_KEY].locked())

    async def test_flow_explicit_selection_progress_and_one_native_login(self):
        d=self._d();f=new_flow()
        choices=d.local_subnets([self.adapt("e","10.0.5.19",24)])
        found={"10.0.5.22":probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN),
               "10.0.5.23":probe.Evidence(frozenset(),True,PIN)}
        binder=AsyncMock(return_value=sample("vantiva_fga2235"))
        with patch.object(cfg,"available_subnets",AsyncMock(return_value=choices)),patch.object(cfg,"full_scan",AsyncMock(return_value=d.ScanResult(found,20,253,"timeout"))) as scan,patch.object(cfg,"probe",return_value=found["10.0.5.23"]) as public,patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
            menu=await f.async_step_user();self.assertIn("full_search",menu["menu_options"]);scan.assert_not_awaited()
            r=await f.async_step_full_search();self.assertEqual(r["step_id"],"full_search")
            r=await f.async_step_full_search({"subnet":"8.8.8.0/24","confirm_scan":True});self.assertEqual(r["errors"],{"base":"full_subnet_invalid"})
            r=await f.async_step_full_search({"subnet":"10.0.5.0/24","confirm_scan":False});self.assertEqual(r["errors"],{"base":"confirm_required"})
            scan.assert_not_awaited();public.assert_not_called();binder.assert_not_awaited()
            r=await f.async_step_full_search({"subnet":"10.0.5.0/24","confirm_scan":True});self.assertEqual(r["type"],"progress")
            repeat=await f.async_step_full_scanning();self.assertIs(repeat["progress_task"],r["progress_task"])
            await r["progress_task"]
            done=await f.async_step_full_scanning();self.assertEqual(done["next_step_id"],"full_results");scan.assert_awaited_once()
            results=await f.async_step_full_results();self.assertEqual(results["step_id"],"full_partial_results")
            self.assertEqual(results["description_placeholders"],{"count":"2","checked":"20","total":"253"})
            chosen=await f.async_step_full_partial_results({"discovery_host":"10.0.5.23"})
            self.assertEqual(chosen["step_id"],"discovery_credentials");binder.assert_not_awaited();public.assert_not_called()
            r=await f.async_step_discovery_credentials(INPUT)
            self.assertEqual(r["step_id"],"customer_contact")
            binder.assert_awaited_once();self.assertEqual(binder.call_args.args[1:3],("srp","10.0.5.23"))
            self.assertEqual(scan.call_args.args[1],"10.0.5.0/24")
            self.assertEqual(set(scan.call_args.kwargs),{"progress","expected"})

    async def test_no_metadata_or_changed_subnet_never_probes(self):
        d=self._d();f=new_flow();metadata=[self.adapt("e","10.0.5.19",24)]
        chosen=d.local_subnets(metadata)["10.0.5.0/24"]
        with patch.object(d,"adapters",AsyncMock(return_value=[self.adapt("e","10.0.6.19",24)])),patch.object(d,"_check_host") as check:
            r=await d.full_scan(f.hass,"10.0.5.0/24",expected=chosen)
            self.assertEqual(r.status,"invalid");check.assert_not_called()
        with patch.object(cfg,"available_subnets",AsyncMock(return_value={})),patch.object(cfg,"full_scan",AsyncMock()) as scan:
            r=await f.async_step_full_search();self.assertEqual(r["step_id"],"full_search_unavailable");scan.assert_not_awaited()
        f._full_selected=chosen;f._discovery_host="10.0.5.22"
        f._discovered={"10.0.5.22":probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN)}
        with patch.object(cfg,"available_subnets",AsyncMock(return_value={})),patch.object(cfg,"probe") as public,patch.object(cfg,"authenticate",AsyncMock()) as authmock:
            r=await f.async_step_discovery_credentials(INPUT)
            self.assertEqual(r["errors"],{"base":"wrong_model"});public.assert_not_called();authmock.assert_not_awaited()

class ReachabilityTests(unittest.IsolatedAsyncioTestCase):
    def mod(self):return importlib.import_module(pkg+".reachability")
    async def test_only_one_explicit_private_address_and_no_secrets(self):
        r=self.mod();f=new_flow()
        with patch.object(r,"probe",return_value=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN,None,True)) as public:
            for host in ("8.8.8.8","192.168.1.1/24","https://192.168.1.1","192.168.1.1:80","example.invalid","127.0.0.1","169.254.1.1","::1",None):
                self.assertEqual((await r.check_host(f.hass,host)).status,"invalid")
            public.assert_not_called()
            result=await r.check_host(f.hass,"10.0.5.22")
            self.assertEqual(result.status,"found");self.assertEqual(result.code,"HGW-000")
            public.assert_called_once_with("10.0.5.22")
    async def test_native_response_distinguished_and_error_codes_safe(self):
        r=self.mod();f=new_flow()
        cases=[
            (probe.Evidence(frozenset(),False,None,None,True),"responded","HGW-116"),
            (probe.Evidence(frozenset({"kaon_pg2380g","kaon_pg2390g"}),False,PIN,None,True),"conflict","HGW-108"),
            (probe.Evidence(frozenset(),False,None,"timeout",False),"timeout","HGW-101"),
            (probe.Evidence(frozenset(),False,None,"unreachable",False),"unreachable","HGW-103"),
            (probe.Evidence(frozenset(),False,None,"refused",False),"refused","HGW-102"),
            (probe.Evidence(frozenset(),False,None,"tls",False),"tls","HGW-105"),
            (probe.Evidence(frozenset(),False,None,"connection",False),"connection","HGW-104"),
            (probe.Evidence(frozenset(),False,None,"SECRET 192.0.2.99",False),"unknown","HGW-111"),
            (probe.Evidence(frozenset({"unverified-name"}),False,PIN,None,True),"unknown","HGW-111"),
            (probe.Evidence(frozenset({"kaon_pg2380g"}),False,None,None,True),"unknown","HGW-111"),
            (probe.PinChanged("SECRET 192.0.2.99"),"certificate_changed","HGW-106"),
            (probe.ProbeError("password=SECRET 192.0.2.99","refused"),"refused","HGW-102"),
        ]
        for reply,status,code in cases:
            with patch.object(r,"probe",side_effect=[reply]):
                result=await r.check_host(f.hass,"192.168.50.10")
                self.assertEqual(result.status,status);self.assertEqual(result.code,code)
                self.assertIsNone(result.evidence)
                self.assertNotIn("SECRET",repr(result));self.assertNotIn("192.0.2.99",repr(result))
    def test_pg2380_t12_login_page_public_probe(self):
        def read(host,port,path,deadline,pin=None,**kwargs):
            if port==443 and path=="/login":
                return b"<html><title>Kaon PG2380G</title></html>","a"*64
            return None,"a"*64 if port==443 else None
        with patch.object(probe,"read_public",side_effect=read):
            evidence=probe.probe("192.168.50.10")
            self.assertEqual(evidence.model,"kaon_pg2380g")
    def test_actual_probe_records_public_response_not_model_assumption(self):
        with patch.object(probe,"read_public",return_value=(None,None)) as public:
            evidence=probe.probe("192.168.50.10")
            self.assertTrue(evidence.responded);self.assertIsNone(evidence.model);self.assertIsNone(evidence.failure)
            self.assertEqual(public.call_count,6)
            self.assertTrue(all(call.args[0]=="192.168.50.10" and call.args[1] in (80,443) for call in public.call_args_list))
        with patch.object(probe,"read_public",side_effect=probe.ProbeError("SECRET","refused")):
            evidence=probe.probe("192.168.50.10")
            self.assertFalse(evidence.responded);self.assertEqual(evidence.failure,"refused")
    async def test_timeout_and_other_check_busy(self):
        r=self.mod();h=new_flow().hass;gate=asyncio.Event();cancelled=[]
        async def executor(fn,host):
            self.assertIs(fn,r.probe);self.assertEqual(host,"10.0.5.22")
            gate.set()
            try:await asyncio.sleep(10)
            finally:cancelled.append(True)
        h.async_add_executor_job=executor
        with patch.object(r,"CHECK_TIMEOUT",.02):
            task=asyncio.create_task(r.check_host(h,"10.0.5.22"))
            await asyncio.wait_for(gate.wait(),.2)
            busy=await r.check_host(h,"10.0.5.23")
            result=await asyncio.wait_for(task,.5)
        self.assertEqual(busy.status,"busy");self.assertEqual(result.status,"timeout")
        self.assertEqual(cancelled,[True]);self.assertFalse(h.data[r.LOCK_KEY].locked())
    async def test_flow_opt_in_no_auth_until_separate_continue(self):
        r=self.mod();f=new_flow()
        e=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN,None,True)
        authmock=AsyncMock(return_value=sample())
        with patch.object(cfg,"check_host",AsyncMock(return_value=r.CheckResult("found",e))) as check,patch.object(cfg,"probe",return_value=e) as public,patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",authmock):
            menu=await f.async_step_user();self.assertIn("reachability",menu["menu_options"])
            form=await f.async_step_reachability();self.assertEqual({field.key for field in form["data_schema"].schema},{"host","confirm_probe"});check.assert_not_awaited()
            for data,error in [({"host":"8.8.8.8","confirm_probe":True},"private_address_required"),({"host":"192.168.50.10","confirm_probe":False},"confirm_required")]:
                invalid=await f.async_step_reachability(data);self.assertEqual(invalid["errors"]["base"],error)
            check.assert_not_awaited();public.assert_not_called();authmock.assert_not_awaited()
            result=await f.async_step_reachability({"host":"192.168.50.10","confirm_probe":True,"password":"SECRET"})
            self.assertEqual(result["step_id"],"reachability_found")
            self.assertEqual(result["description_placeholders"]["model"],reg.MODELS["kaon_pg2380g"])
            self.assertIn("reachability_continue",result["menu_options"])
            check.assert_awaited_once_with(f.hass,"192.168.50.10")
            self.assertNotIn("SECRET",str(result));self.assertNotIn(PIN,str(result));public.assert_not_called();authmock.assert_not_awaited()
            again=await f.async_step_reachability_found();self.assertEqual(again,result);check.assert_awaited_once()
            form=await f.async_step_reachability_continue();self.assertEqual(form["step_id"],"discovery_credentials")
            public.assert_not_called();authmock.assert_not_awaited()
            final=await f.async_step_discovery_credentials(INPUT)
            self.assertEqual(final["step_id"],"customer_contact")
            public.assert_called_once_with("192.168.50.10");authmock.assert_awaited_once()
            self.assertEqual(authmock.call_args.args[2],"192.168.50.10")
    async def test_negative_status_and_duplicate_no_continue_fallback(self):
        r=self.mod();f=new_flow()
        e=probe.Evidence(frozenset({"kaon_pg2380g"}),False,PIN,None,True)
        with patch.object(cfg,"check_host",AsyncMock(return_value=r.CheckResult("responded"))) as check,patch.object(cfg,"authenticate",AsyncMock()) as authmock:
            await f.async_step_reachability()
            result=await f.async_step_reachability({"host":"172.16.8.10","confirm_probe":True})
            self.assertEqual(result["step_id"],"reachability_responded")
            self.assertEqual(result["menu_options"],["manual","search","full_search","reachability"])
            self.assertEqual(result["description_placeholders"]["code"],"HGW-116")
            self.assertEqual((await f.async_step_reachability_continue())["step_id"],"reachability")
            check.assert_awaited_once();authmock.assert_not_awaited()
        duplicate=entry(host="192.168.50.10");f=new_flow([duplicate])
        with patch.object(cfg,"check_host",AsyncMock(return_value=r.CheckResult("found",e))),patch.object(cfg,"authenticate",AsyncMock()) as authmock:
            await f.async_step_reachability()
            result=await f.async_step_reachability({"host":"192.168.50.10","confirm_probe":True})
            self.assertNotIn("reachability_continue",result["menu_options"])
            denied=await f.async_step_reachability_continue()
            self.assertEqual(denied["reason"],"already_configured");authmock.assert_not_awaited()
    def test_translation_routes_and_scope_language(self):
        import json
        root=ROOT/"custom_components/telekom_hgw_ont"
        for path in (root/"strings.json",root/"translations/en.json",root/"translations/hu.json"):
            d=json.loads(path.read_text())["config"]
            for status in ("found","responded","timeout","refused","unreachable","connection","tls","certificate_changed","conflict","invalid","busy","unknown"):
                self.assertIn("reachability_"+status,d["step"])
                self.assertIn("reachability",d["step"]["reachability_"+status]["menu_options"])
            self.assertIn("reachability",d["step"]["discovery_empty"]["menu_options"])
        text=(ROOT/"README.md").read_text(encoding="utf-8")+(ROOT/"UTMUTATO.md").read_text(encoding="utf-8")
        self.assertNotIn("optikai ONT PPPoE/bridge",text)
        self.assertIn("Optikai ONT PPPoE passthrough",text)

class Fast3896PublicVariants(unittest.TestCase):
    def test_exact_hash_native_link_cache_variants(self):
        from hashlib import sha256
        script=b"synthetic known native FAST3896 frontend bytes"
        for page_path,src in (("/2.0/gui/","js/config.js?abcdef0123456789"),
                              ("/2.0/gui/login/","../js/config.js?abcdef0123456789"),
                              ("/","/2.0/gui/js/config.js?abcdef0123456789"),
                              ("/2.0/gui/","js/config.js")):
            canonical="/2.0/gui/js/config.js"+("?abcdef0123456789" if "?" in src else "")
            body=f'<html><title>Sagemcom</title><script src="{src}"></script></html>'.encode()
            seen=[]
            def read(host,port,path,deadline,pin=None):
                seen.append((port,path,pin))
                if port==443 and path==page_path:return body,PIN
                if port==443 and path==canonical:return script,PIN
                return None,PIN if port==443 else None
            with patch.object(probe,"read_public",side_effect=read),patch.object(probe,"CABLE_HASH",sha256(script).hexdigest()):
                result=probe.probe(HOST)
            self.assertEqual(result.model,"sagemcom_fast3896")
            self.assertIn((443,canonical,PIN),seen)
    def test_other_hash_or_untrusted_link_never_identifies_model(self):
        from hashlib import sha256
        invalid=("https://evil.invalid/2.0/gui/js/config.js?abcdef0123456789",
                 "//evil.invalid/2.0/gui/js/config.js?abcdef0123456789",
                 "/2.0/gui/js/config.js?token=SECRET",
                 "/2.0/gui/js/config.js?abcdef0123456789/../wrong",
                 "js/config.js?abcd","/other/config.js?abcdef0123456789")
        for src in invalid:
            body=f'<title>Sagemcom</title><script src="{src}"></script>'.encode()
            seen=[]
            def read(host,port,path,deadline,pin=None):
                seen.append(path)
                return (body,PIN) if port==443 and path=="/2.0/gui/" else (None,PIN if port==443 else None)
            with patch.object(probe,"read_public",side_effect=read):
                result=probe.probe(HOST)
            self.assertIsNone(result.model)
            self.assertTrue(all(p in probe.PATHS or p=="/login" for p in seen))
        body=b'<title>Sagemcom</title><script src="js/config.js?abcdef0123456789"></script>'
        def wrong(host,port,path,deadline,pin=None):
            return (body,PIN) if port==443 and path=="/2.0/gui/" else (b"other model config",PIN) if port==443 and "config.js?" in path else (None,PIN if port==443 else None)
        with patch.object(probe,"read_public",side_effect=wrong),patch.object(probe,"CABLE_HASH",sha256(b"known").hexdigest()):
            self.assertIsNone(probe.probe(HOST).model)
