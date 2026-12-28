from pathlib import Path
"""HA option-flow interface smoke with local stubs; no actual HA or network."""
import types
import sys
import importlib
import asyncio
import unittest
from unittest.mock import patch
from test_pg2380g import api

def module(name,**attrs):
    m=types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name]=m
    return m

class Required:
    def __init__(self,key,**kw):
        self.key=key
        self.default=kw.get("default",None)
class Schema:
    def __init__(self,schema): self.schema=schema
class BaseFlow:
    def __init_subclass__(cls,**kwargs): super().__init_subclass__()
    def async_show_form(self,**kwargs): return {"type":"form",**kwargs}
    def async_show_menu(self,**kwargs): return {"type":"menu",**kwargs}
    def async_abort(self,**kwargs): return {"type":"abort",**kwargs}
    def async_create_entry(self,**kwargs): return {"type":"create",**kwargs}
class TextSelector:
    def __init__(self,*args,**kwargs): pass

module("voluptuous",Required=Required,Optional=Required,Schema=Schema,In=lambda x:x,All=lambda *x:x,Coerce=lambda x:x,Range=lambda **x:x)
module("homeassistant")
module("homeassistant.config_entries",ConfigFlow=BaseFlow,ConfigFlowResult=dict,OptionsFlow=BaseFlow)
module("homeassistant.const",CONF_HOST="host",CONF_PASSWORD="password",CONF_USERNAME="username")
module("homeassistant.core",callback=lambda f:f)
module("homeassistant.helpers")
module("homeassistant.helpers.selector",TextSelector=TextSelector,TextSelectorConfig=dict,TextSelectorType=types.SimpleNamespace(PASSWORD="password"))
spec=importlib.util.spec_from_file_location("kaon_pg2380g.config_flow", Path(__file__).with_name("legacy_config_flow.py"))
cfg=importlib.util.module_from_spec(spec);sys.modules[spec.name]=cfg;spec.loader.exec_module(cfg)
opts=importlib.import_module("kaon_pg2380g.options")
for _n in dir(opts):
    if _n.endswith("OptionsFlow") and _n!="OptionsFlow":setattr(cfg,_n,getattr(opts,_n))

class Co:
    last_update_success=True
    data={"wifi_24_profile_writable":True,"wifi_24_password_writable":True,"wifi_24_ssid":"Old","wifi_24_security_options":["wpa2-psk","wpa3-psk"],
          "wifi_24_security_value":"wpa2-psk","wifi_24_steering_writable":True,"wifi_24_steering_enabled":True}
    def __init__(self):self.actions=[];self.changes=[]
    async def async_system_action(self,a,confirmed):
        self.actions.append((a,confirmed))
        return "uncertain"
    async def async_change_wifi(self,b,field,value):
        self.changes.append((b,field,value))

class Entries:
    def __init__(self):self.updates=[]
    def async_entries(self,domain):return []
    def async_update_entry(self,entry,**kwargs):
        self.updates.append(kwargs)
        for k,v in kwargs.items():setattr(entry,k,v)

class TestOptions(unittest.TestCase):
    def flow(self,pending=False):
        f=cfg.KaonOptionsFlow()
        f.config_entry=types.SimpleNamespace(entry_id="entry-test",unique_id="serialtest",data={"host":"192.168.10.1","username":"admin","password":"old","fingerprint":"0"*64},
                                             options={"factory_reset_pending":True} if pending else {},
                                             runtime_data=Co())
        entries=Entries()
        async def do(f,*args):return f(*args)
        f.hass=types.SimpleNamespace(config_entries=entries,async_add_executor_job=do)
        return f
    @staticmethod
    def field(result,key):
        return next(x for x in result["data_schema"].schema if x.key==key)

    def test_reset_unchecked_and_pauses(self):
        f=self.flow()
        r=asyncio.run(f.async_step_factory_reset())
        self.assertIs(self.field(r,"ack").default,False)
        self.assertFalse(f.config_entry.runtime_data.actions)
        r=asyncio.run(f.async_step_factory_reset({"ack":False}))
        self.assertEqual(r["errors"]["base"],"confirm_required")
        self.assertFalse(f.config_entry.runtime_data.actions)
        r=asyncio.run(f.async_step_factory_reset({"ack":True}))
        self.assertEqual(r["reason"],"factory_reset_uncertain")
        self.assertEqual(f.config_entry.runtime_data.actions,[("system_reset",True)])
        self.assertTrue(f.config_entry.options["factory_reset_pending"])
        self.assertNotIn("factory_reset",asyncio.run(f.async_step_init())["menu_options"])
        self.assertEqual(asyncio.run(f.async_step_factory_reset({"ack":True}))["reason"],"reset_pending")
        self.assertEqual(len(f.config_entry.runtime_data.actions),1)

    def test_wifi_ack_and_no_password_persistent(self):
        f=self.flow()
        asyncio.run(f.async_step_wifi_24({"setting":"password"}))
        r=asyncio.run(f.async_step_wifi_change())
        self.assertIsNone(self.field(r,"value").default)
        self.assertIs(self.field(r,"ack").default,False)
        r=asyncio.run(f.async_step_wifi_change({"ack":False,"value":"synthetic"}))
        self.assertEqual(r["errors"]["base"],"confirm_required")
        self.assertFalse(f.config_entry.runtime_data.changes)
        r=asyncio.run(f.async_step_wifi_change({"ack":True,"value":"syntheticNew123"}))
        self.assertEqual(r["type"],"create")
        self.assertEqual(f.config_entry.runtime_data.changes,[(0,"password","syntheticNew123")])
        self.assertNotIn("syntheticNew123",repr(r["data"]))

    def test_nat_requires_explicit_checkbox(self):
        f=self.flow()
        co=f.config_entry.runtime_data
        co.data={**co.data,"port_forward_available":True,"port_forward_writable":True,"lan_ipv4":"192.168.10.1","lan_mask":"255.255.255.0"}
        changes=[]
        async def change(action,rule):changes.append((action,rule))
        co.async_change_port_forward=change
        rule={"description":"mock","protocol":"TCP","external_port":41023,"internal_client":"192.168.10.99","internal_port":41024}
        self.assertIn("port_forward",asyncio.run(f.async_step_init())["menu_options"])
        r=asyncio.run(f.async_step_port_forward_add(rule))
        self.assertEqual(r["step_id"],"port_forward_confirm")
        self.assertIs(self.field(r,"ack").default,False)
        self.assertEqual(asyncio.run(f.async_step_port_forward_confirm({"ack":False}))["errors"]["base"],"confirm_required")
        self.assertFalse(changes)
        self.assertEqual(asyncio.run(f.async_step_port_forward_confirm({"ack":True}))["reason"],"nat_success")
        self.assertEqual(changes,[("add",rule)])

    def test_dmz_requires_unchecked_confirmation(self):
        f=self.flow();co=f.config_entry.runtime_data
        co.data={**co.data,"dmz_writable":True,"dmz_enabled":False,"dmz_destination":"—","lan_ipv4":"192.168.10.1","lan_mask":"255.255.255.0"}
        changes=[]
        async def change(data,confirmed):changes.append((data,confirmed))
        co.async_change_dmz=change
        r=asyncio.run(f.async_step_dmz())
        self.assertIs(self.field(r,"enabled").default,False)
        self.assertEqual(self.field(r,"destination").default,"")
        r=asyncio.run(f.async_step_dmz({"enabled":True,"destination":"192.168.10.99"}))
        self.assertEqual(r["step_id"],"dmz_confirm");self.assertIs(self.field(r,"ack").default,False)
        self.assertEqual(asyncio.run(f.async_step_dmz_confirm({"ack":False}))["errors"]["base"],"confirm_required")
        self.assertFalse(changes)
        self.assertEqual(asyncio.run(f.async_step_dmz_confirm({"ack":True}))["reason"],"dmz_success")
        self.assertEqual(changes,[({"enabled":True,"destination":"192.168.10.99"},True)])

    def test_explicit_reconnect_new_credentials_only(self):
        f=self.flow(pending=True)
        self.assertIn("reconnect",asyncio.run(f.async_step_init())["menu_options"])
        r=asyncio.run(f.async_step_reconnect())
        self.assertIsNone(self.field(r,"password").default)
        classes=[]
        class Client:
            def __init__(self,host,user,pw,pin):
                classes.append((host,user,pw,pin))
            def poll(self):
                return {"model":"PG2380G","device_id":"serialtest"}
        with patch.object(opts,"discover_fingerprint",return_value="1"*64),patch.object(opts,"KaonClient",Client):
            r=asyncio.run(f.async_step_reconnect({"host":"192.168.10.1","username":"admin","password":"new-login","isolated":True}))
            self.assertEqual(r["step_id"],"reconnect_certificate")
            self.assertIs(self.field(r,"approve").default,False)
            self.assertFalse(classes)
            asyncio.run(f.async_step_reconnect_certificate({"approve":False}))
            self.assertFalse(classes)
            r=asyncio.run(f.async_step_reconnect_certificate({"approve":True}))
            self.assertEqual(r["reason"],"reconnect_success")
            self.assertEqual(classes,[("192.168.10.1","admin","new-login","1"*64)])
            self.assertEqual(f.config_entry.data["password"],"new-login")
            self.assertNotIn("factory_reset_pending",f.config_entry.options)

if __name__=="__main__":
    unittest.main(verbosity=2)

class TestGuestOptions(TestOptions):
    def test_guest_profile_options_confirm_and_isolate(self):
        f=self.flow();co=f.config_entry.runtime_data
        co.data={**co.data,"wifi_6_guest_profile_writable":True,"wifi_6_guest_ssid":"Guest","wifi_6_guest_security_options":["WPA3-Personal"],"wifi_6_guest_security_value":"WPA3-Personal"}
        self.assertIn("guest_6",asyncio.run(f.async_step_init())["menu_options"])
        r=asyncio.run(f.async_step_guest_6({"setting":"password"}))
        self.assertEqual(r["step_id"],"guest_change")
        self.assertIsNone(self.field(r,"value").default)
        r=asyncio.run(f.async_step_guest_change({"value":"SyntheticGuest123","ack":False}))
        self.assertEqual(r["errors"]["base"],"confirm_required")
        self.assertFalse(co.changes)
        r=asyncio.run(f.async_step_guest_change({"value":"SyntheticGuest123","ack":True}))
        self.assertEqual(r["type"],"create")
        self.assertEqual(co.changes,[(2,"guest_password","SyntheticGuest123")])
        self.assertNotIn("SyntheticGuest123",repr(r["data"]))


class TestAutoInitialSetup(unittest.TestCase):
    def flow(self):
        f=cfg.KaonConfigFlow()
        async def run(fn,*args):return fn(*args)
        async def unique_id(v):f.unique_id=v
        f.hass=types.SimpleNamespace(async_add_executor_job=run)
        f.async_set_unique_id=unique_id
        f._abort_if_unique_id_configured=lambda:None
        return f
    def test_auto_setup_no_extra_approval(self):
        f=self.flow();calls=[]
        class Client:
            def __init__(self,host,user,pw,pin):calls.append(("client",host,pin))
            def poll(self):
                return {'model': 'Kaon PG2380G', 'device_id': 'testserial'}
        with patch.object(cfg,"discover_fingerprint",return_value="a"*64) as discover,patch.object(cfg,"KaonClient",Client):
            r=asyncio.run(f.async_step_user())
            keys={x.key for x in r["data_schema"].schema}
            self.assertNotIn("approve",keys)
            self.assertNotIn("fingerprint",keys)
            self.assertEqual("isolated" in keys,False)
            r=asyncio.run(f.async_step_user({"host":"192.168.10.1","username":"admin","password":"DummySecret"}))
            self.assertEqual(r["type"],"create")
            self.assertEqual(r["data"]["fingerprint"],"a"*64)
            self.assertEqual(discover.call_count,2)
            self.assertEqual(calls,[("client","192.168.10.1","a"*64)])

    def test_changed_peer_never_calls_client(self):
        f=self.flow()
        with patch.object(cfg,"discover_fingerprint",side_effect=["a"*64,"b"*64]),patch.object(cfg,"KaonClient") as client:
            r=asyncio.run(f.async_step_user({"host":"192.168.10.1","username":"admin","password":"DummySecret"}))
            self.assertEqual(r["errors"],{"base":"certificate_changed"})
            client.assert_not_called()
