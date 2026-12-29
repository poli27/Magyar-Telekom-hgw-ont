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
                menu=await f.async_step_user()
                self.assertEqual(menu["menu_options"],["search","manual"])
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
        def public(host):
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
            self.assertEqual(menu["menu_options"],["search","manual"])
            manual=await f.async_step_manual()
            self.assertEqual(manual["step_id"],"manual")
            search.assert_not_awaited()
    async def test_zero_search_results_have_manual_and_retry(self):
        f=new_flow()
        with patch.object(cfg,"discover",AsyncMock(return_value={})) as search,patch.object(cfg,"authenticate",AsyncMock()) as bind:
            r=await f.async_step_search()
            self.assertEqual(r["step_id"],"discovery_empty")
            self.assertEqual(r["menu_options"],["manual","search"])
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
            self.assertEqual(r["type"],"create")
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
            self.assertEqual(r["type"],"create");binder.assert_awaited_once()

    async def test_timeout_budget_and_cancel_pending_probes(self):
        d=importlib.import_module(pkg+".discovery")
        network=types.SimpleNamespace(async_get_adapters=AsyncMock(return_value=self.adapters(("192.168.10.5",24))))
        components=types.ModuleType("homeassistant.components");components.network=network
        cancelled=[]
        async def executor(fn,*args):
            if fn is d.local_routes:return [("eth0","192.168.10.254")]
            try:await asyncio.sleep(60)
            finally:cancelled.append(args[0])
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
