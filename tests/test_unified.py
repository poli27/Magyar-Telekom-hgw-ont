"""Offline regression for unified entry point and binding; no network or running HA."""
import asyncio
import importlib
from pathlib import Path
import sys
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
    f.hass=types.SimpleNamespace(config_entries=Entries(entries),async_add_executor_job=executor)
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
                first=await f.async_step_user()
                self.assertEqual({k.key for k in first["data_schema"].schema},{"host","username","password"})
                binder=AsyncMock(return_value=auth.Binding(model,"synthetic001",{"identity":PIN} if model in reg.HTTP else {"fingerprint":PIN}))
                with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset({model}))),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
                    r=await f.async_step_user(INPUT)
                    if model in reg.CABLE_KAON:
                        self.assertEqual(r["step_id"],"isolated_modem");binder.assert_not_awaited()
                        no=await f.async_step_isolated_modem({"isolated":False})
                        self.assertEqual(no["errors"]["base"],"isolation_required");binder.assert_not_awaited()
                        r=await f.async_step_isolated_modem({"isolated":True})
                    self.assertEqual(r["type"],"create")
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
            self.assertEqual(r["type"],"create");binder.assert_awaited_once()
    async def test_srp_one_family_attempt(self):
        f=new_flow();binder=AsyncMock(return_value=sample("vantiva_fga2235",serial="SYNTHETIC",mac="020000000001"))
        with patch.object(cfg,"probe",return_value=probe.Evidence(frozenset(),True,PIN)),patch.object(cfg,"_validated_trust",AsyncMock(return_value=PIN)),patch.object(cfg,"authenticate",binder):
            r=await f.async_step_user(INPUT)
        self.assertEqual(r["data"]["modem_model"],"vantiva_fga2235")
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

class DispatchTests(unittest.IsolatedAsyncioTestCase):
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
