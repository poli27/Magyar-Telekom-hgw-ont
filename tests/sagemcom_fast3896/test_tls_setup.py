"""Offline initial trust, repin and TLS race regression tests."""
import asyncio,importlib,sys,types,unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch,MagicMock
root=Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"sagemcom_fast3896"
pkg=types.ModuleType("sagemcom_fast3896");pkg.__path__=[str(root)];sys.modules[pkg.__name__]=pkg
def mod(name,**attrs):
 m=types.ModuleType(name);m.__dict__.update(attrs);sys.modules[name]=m;return m
class Required:
 def __init__(self,key,**kwargs):self.key=key;self.default=kwargs.get("default")
class Schema:
 def __init__(self,schema):self.schema=schema
class BaseFlow:
 def __init_subclass__(cls,**kwargs):super().__init_subclass__()
 def async_show_form(self,**kwargs):return {"type":"form",**kwargs}
 def async_abort(self,**kwargs):return {"type":"abort",**kwargs}
 def async_create_entry(self,**kwargs):return {"type":"create",**kwargs}
 async def async_set_unique_id(self,v):self.unique_id=v
 def _abort_if_unique_id_configured(self,**kwargs):pass
 def _abort_if_unique_id_mismatch(self,**kwargs):
  if self.unique_id!=self._entry.unique_id:raise AssertionError("Wrong device")
 def _get_reauth_entry(self):return self._entry
 def _get_reconfigure_entry(self):return self._entry
 def async_update_reload_and_abort(self,entry,**kwargs):return {"type":"updated",**kwargs}
class Selector:
 def __init__(self,*args,**kwargs):pass
mod("voluptuous",Required=Required,Optional=Required,Schema=Schema,In=lambda x:x)
mod("homeassistant")
mod("homeassistant.config_entries",ConfigFlow=BaseFlow,ConfigFlowResult=dict,OptionsFlow=BaseFlow)
mod("homeassistant.const",CONF_HOST="host",CONF_PASSWORD="password",CONF_USERNAME="username",Platform=types.SimpleNamespace(BINARY_SENSOR="binary_sensor",SENSOR="sensor",SELECT="select",SWITCH="switch",BUTTON="button"))
mod("homeassistant.core",callback=lambda f:f)
mod("homeassistant.helpers",aiohttp_client=types.SimpleNamespace(async_get_clientsession=lambda _:None))
mod("homeassistant.helpers.selector",BooleanSelector=Selector,NumberSelector=Selector,NumberSelectorConfig=dict,NumberSelectorMode=types.SimpleNamespace(BOX="box"),TextSelector=Selector,TextSelectorConfig=dict,TextSelectorType=types.SimpleNamespace(PASSWORD="password"))
spec=importlib.util.spec_from_file_location("sagemcom_fast3896.config_flow", Path(__file__).with_name("legacy_config_flow.py"))
cfg=importlib.util.module_from_spec(spec);sys.modules[spec.name]=cfg;spec.loader.exec_module(cfg)
opts=importlib.import_module("sagemcom_fast3896.options")
for _n in dir(opts):
    if _n.endswith("OptionsFlow") and _n!="OptionsFlow":setattr(cfg,_n,getattr(opts,_n))
tls=importlib.import_module("sagemcom_fast3896.tls_discovery")
PIN1="a"*64; PIN2="b"*64
INFO={"ModelName":"FAST3896_MAGYAR","ModelNumber":"FAST3896","SerialNumber":"SYNTHETIC123"}
INPUT={"host":"192.168.10.1","username":"admin","password":"DummySecret"}
class TestDiscovery(unittest.TestCase):
 def test_private_tls_only(self):
  raw=MagicMock();peer=MagicMock();ctx=MagicMock()
  raw.__enter__.return_value=raw;peer.__enter__.return_value=peer
  peer.getpeercert.return_value=b"Synthetic certificate";ctx.wrap_socket.return_value=peer
  with patch.object(tls.ssl,"SSLContext",return_value=ctx),patch.object(tls.socket,"create_connection",return_value=raw) as connect:
   self.assertEqual(tls.discover_fingerprint(INPUT["host"]),sha256(b"Synthetic certificate").hexdigest())
   connect.assert_called_once_with((INPUT["host"],443),timeout=5);raw.settimeout.assert_called_once_with(5)
   ctx.wrap_socket.assert_called_once_with(raw,server_hostname=INPUT["host"])
   peer.getpeercert.assert_called_once_with(binary_form=True)
   peer.send.assert_not_called();peer.sendall.assert_not_called()
   for h in ("example.com","127.0.0.1","8.8.8.8","192.168.10.1:443","https://192.168.10.1"):
    with self.assertRaises(tls.FingerprintDiscoveryError):tls.discover_fingerprint(h)
   self.assertEqual(connect.call_count,1)
 def test_unreachable(self):
  with patch.object(tls.socket,"create_connection",side_effect=TimeoutError()):
   with self.assertRaises(tls.FingerprintDiscoveryError):tls.discover_fingerprint(INPUT["host"])
class TestConfigFlow(unittest.TestCase):
 def flow(self,pins):
  f=cfg.Fast3896ConfigFlow();queue=iter(pins);self.calls=[]
  async def job(fn,host):
   self.calls.append(("discover",host));v=next(queue)
   if v is None:raise tls.FingerprintDiscoveryError("timeout")
   return v
  async def validate(host,user,pw,pin):
   self.calls.append(("login",host,pin));return INFO,{}
  f.hass=types.SimpleNamespace(async_add_executor_job=job);f._async_validate=validate
  f._entry=types.SimpleNamespace(data={**INPUT,"fingerprint":PIN1},unique_id="synthetic123")
  return f
 def test_auto_pins_no_field(self):
  f=self.flow([PIN1,PIN1]);r=asyncio.run(f.async_step_user())
  self.assertEqual({k.key for k in r["data_schema"].schema},{"host","username","password"})
  r=asyncio.run(f.async_step_user(INPUT));self.assertEqual(r["data"]["fingerprint"],PIN1)
  self.assertEqual(self.calls,[("discover",INPUT["host"]),("discover",INPUT["host"]),("login",INPUT["host"],PIN1)])
 def test_certificate_change_before_login(self):
  f=self.flow([PIN1,PIN2]);r=asyncio.run(f.async_step_user(INPUT))
  self.assertEqual(r["errors"],{"base":"certificate_changed"});self.assertEqual(len(self.calls),2)
 def test_unreachable_manual_fallback_no_password_retained(self):
  f=self.flow([None,PIN1]);r=asyncio.run(f.async_step_user(INPUT))
  self.assertEqual(r["step_id"],"manual_fingerprint");self.assertNotIn("password",f._manual_data)
  r=asyncio.run(f.async_step_manual_fingerprint({**INPUT,"fingerprint":":".join(["AA"]*32)}))
  self.assertEqual(r["data"]["fingerprint"],PIN1);self.assertEqual(self.calls[-1],("login",INPUT["host"],PIN1))
 def test_manual_mismatch_never_logs_in(self):
  f=self.flow([None,PIN2]);asyncio.run(f.async_step_user(INPUT))
  r=asyncio.run(f.async_step_manual_fingerprint({**INPUT,"fingerprint":PIN1}))
  self.assertEqual(r["errors"],{"base":"fingerprint_mismatch"});self.assertEqual(len(self.calls),2)
 def test_existing_reauth_never_repins(self):
  f=self.flow([PIN2]);r=asyncio.run(f.async_step_reauth_confirm(INPUT))
  self.assertEqual(r["errors"],{"base":"certificate_changed"});self.assertEqual(self.calls,[("discover",INPUT["host"])])
 def test_reconfigure_requires_exact_manual_override(self):
  f=self.flow([PIN2,PIN2]);r=asyncio.run(f.async_step_reconfigure(INPUT))
  self.assertEqual(r["errors"],{"base":"certificate_changed"})
  r=asyncio.run(f.async_step_reconfigure({**INPUT,"fingerprint":PIN2}))
  self.assertEqual(r["data_updates"]["fingerprint"],PIN2);self.assertEqual(self.calls[-1],("login",INPUT["host"],PIN2))
 def test_reauth_saved_pin_works(self):
  f=self.flow([PIN1]);r=asyncio.run(f.async_step_reauth_confirm(INPUT));self.assertEqual(r["data_updates"]["fingerprint"],PIN1)
 def test_wrong_device_not_created(self):
  f=self.flow([PIN1,PIN1])
  async def invalid(*args):return {"ModelName":"FGA2235","ModelNumber":"FGA2235","SerialNumber":"SYNTHETIC"},{}
  f._async_validate=invalid;r=asyncio.run(f.async_step_user(INPUT));self.assertEqual(r["errors"],{"base":"wrong_model"})
 def test_invalid_host_never_attempts_connection(self):
  f=self.flow([]);r=asyncio.run(f.async_step_user({**INPUT,"host":"8.8.8.8"}));self.assertEqual(r["errors"],{"base":"invalid_host"});self.assertEqual(self.calls,[])

 def test_pin_change_at_authenticated_connection(self):
  class ChangedPinClient:
   def __init__(self,*args,**kw):self.pin=kw["fingerprint"]
   async def async_get_device_info(self):raise cfg.SagemcomConnectionError("Modem certificate fingerprint changed")
  f=cfg.Fast3896ConfigFlow();f.hass=object()
  with patch.object(cfg,"Fast3896Client",ChangedPinClient):
   _,err=asyncio.run(f._async_validate(INPUT["host"],INPUT["username"],INPUT["password"],PIN1))
   self.assertEqual(err,{"base":"certificate_changed"})
