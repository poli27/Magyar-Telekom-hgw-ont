"""Issue #1: synthetic native XMO fixtures and HA-facing mode controls."""
from __future__ import annotations

import asyncio
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

ROOT=Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"sagemcom_fast3896"
sys.path.insert(0,str(ROOT))
import api
import network_data as n
import nat_data
import routed_control as routed

LEGACY=n.NETWORK_PATHS["bridge_mode"]
PROFILE=n.NETWORK_PATHS["bridge_profile"]
RADIO24=n.NETWORK_PATHS["wifi24_enable"]
RADIO5=n.NETWORK_PATHS["wifi5_enable"]
STATUS24=n.NETWORK_PATHS["wifi24_status"]
STATUS5=n.NETWORK_PATHS["wifi5_status"]
INFO="Device/DeviceInfo/"

def raw_mode(legacy,profile,status24=None,status5=None):
    return {LEGACY:legacy,PROFILE:profile,RADIO24:True,RADIO5:True,STATUS24:status24,STATUS5:status5}


class ModeTests(unittest.TestCase):
    def test_reported_conflict_and_existing_bridge_modes(self):
        for legacy,profile in (("OFF","all_ports_bridged"),(False,"one_port_bridged"),("ON",None),(True,"routed")):
            with self.subTest(legacy=legacy,profile=profile):
                values=n.network_values(raw_mode(legacy,profile,"DOWN","DISABLED"))
                self.assertEqual(values["bridge_mode"],"ON")
                self.assertEqual(values["mode"],"bridge")
                self.assertFalse(n.router_mode(values))
                self.assertFalse(n.router_mode(legacy,profile))
                self.assertFalse(nat_data.nat_router_mode(legacy,profile))
                self.assertIs(values["wifi24_enable"],True)
                self.assertIs(n.network_sensor_value({"network":values},"wifi24_enable"),False)
                self.assertIs(n.network_sensor_value({"network":values},"wifi5_enable"),False)
        values=n.network_values(raw_mode(False,"all_ports_bridged","UP",None))
        self.assertIsNone(n.network_sensor_value({"network":values},"wifi24_enable"))
        self.assertIsNone(n.network_sensor_value({"network":values},"wifi5_enable"))

    def test_routed_and_unknown_operational_states(self):
        for legacy,profile in ((False,"routed"),("OFF","routed"),(None,"routed")):
            with self.subTest(legacy=legacy,profile=profile):
                values=n.network_values(raw_mode(legacy,profile,"UP","DORMANT"))
                self.assertEqual(values["bridge_mode"],"OFF")
                self.assertTrue(n.router_mode(values))
                self.assertTrue(nat_data.nat_router_mode(legacy,profile))
                self.assertIs(n.network_sensor_value({"network":values},"wifi24_enable"),True)
                self.assertIs(n.network_sensor_value({"network":values},"wifi5_enable"),False)
        for legacy,profile in ((False,None),("OFF",""),(False,"unknown"),(False,"false"),
                               ("unknown","routed"),(None,None),(False,"router")):
            with self.subTest(legacy=legacy,profile=profile):
                values=n.network_values(raw_mode(legacy,profile,"UP",None))
                self.assertIsNone(values["bridge_mode"])
                self.assertIsNone(values["mode"])
                self.assertFalse(n.router_mode(values))
                self.assertFalse(nat_data.nat_router_mode(legacy,profile))
                self.assertIsNone(n.network_sensor_value({"network":values},"wifi24_enable"))
        values=n.network_values({**raw_mode(False,"routed","UP",None),RADIO24:False})
        self.assertIsNone(values["wifi24_operational"])
        self.assertIsNone(values["wifi5_operational"])
        self.assertIsNone(n.radio_status("SECRET 192.0.2.10"))
        self.assertFalse(n.router_mode({"bridge_mode":"OFF"}))


class NativeClient(api.Fast3896Client):
    def __init__(self,legacy,profile,status24="DOWN",status5="DOWN"):
        super().__init__(None,"192.168.10.1","admin","DUMMY",worker=True,fingerprint="a"*64,expected_id="synthetic123")
        self.raw=raw_mode(legacy,profile,status24,status5)
        self.raw.update({
            "Device/Docsis/CableModem/Status":"OPERATIONAL",
            "Device/Docsis/CableModem/Downstreams":[{"ChannelID":1,"PowerLevel":3.4,"LockStatus":True}],
            "Device/Docsis/CableModem/Upstreams":[],
            INFO+"ModelName":"FAST3896_MAGYAR",INFO+"ModelNumber":"FAST3896",
            INFO+"SerialNumber":"SYNTHETIC123",INFO+"Mode":"GW",INFO+"SoftwareVersion":api.VERIFIED_CONTROL_FIRMWARE,
            routed.MAC_FALLBACK:"02:00:00:00:00:01",
            routed.LAN:[{"Alias":"IP_BR_LAN_ADDRESS","Status":"ENABLED","IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}],
            nat_data.PORT_MAPPINGS:[],
            nat_data.DMZ_ENABLE:False,
            "Device/Hosts/Hosts":[{"Active":True,"HostName":"Example-PC","PhysAddress":"02:00:00:00:00:02","IPAddress":"192.0.2.10","InterfaceType":"Ethernet"}],
            n.NETWORK_PATHS["wifi24_ssid"]:"Example-24",
            n.NETWORK_PATHS["wifi24_security"]:"WPA2_PERSONAL",
            n.NETWORK_PATHS["wifi5_ssid"]:"Example-5",
            n.NETWORK_PATHS["wifi5_security"]:"WPA2_PERSONAL",
            n.NETWORK_PATHS["wifi24_security"].rsplit("/",1)[0]+"/ModesSupported":"WPA2_PERSONAL,WPA2_WPA3_PERSONAL",
            n.STEERING_PATHS[0]:False,
        })
        self.writes=[];self.reads=[];self.malformed=set()
        self._login=AsyncMock()
        self._logout=AsyncMock()
    async def _post(self,actions,priority=False):
        result=[]
        for action in actions:
            path=action["xpath"]
            if action["method"]=="getValue":
                self.reads.append(path)
                ack="XMO_ACTION_ERR" if path in self.malformed else "XMO_NO_ERR"
                result.append({"id":action["id"],"error":{"description":ack},"callbacks":[{"parameters":{"value":self.raw.get(path)}}]})
            elif action["method"]=="setValue":
                self.writes.append(action)
                self.raw[path]=action["parameters"]["value"]
                result.append({"id":action["id"],"error":{"description":"XMO_NO_ERR"}})
            else:raise AssertionError(action["method"])
        return result


class NativeModeTests(unittest.IsolatedAsyncioTestCase):
    async def test_poll_bridge_unknown_and_do_not_query_routed_fields(self):
        for legacy,profile in (("OFF","all_ports_bridged"),(True,None),(False,"one_port_bridged"),(False,None),(False,"unknown")):
            with self.subTest(legacy=legacy,profile=profile):
                client=NativeClient(legacy,profile)
                raw=await client.async_poll(False)
                self.assertEqual(raw["Device/Docsis/CableModem/Status"],"OPERATIONAL")
                self.assertIsNone(raw["nat"]);self.assertIsNone(raw["routed_controls"])
                self.assertEqual(raw["client_list_status"],"unavailable")
                self.assertNotIn("connected_clients",raw)
                self.assertNotIn("Device/Hosts/Hosts",client.reads)
                self.assertNotIn(nat_data.PORT_MAPPINGS,client.reads)
                self.assertEqual(client.reads.count(PROFILE),1)
                self.assertEqual(client.reads.count(LEGACY),1)
                self.assertEqual(client.writes,[])
    async def test_poll_router_keeps_nat_clients_and_operational_status(self):
        client=NativeClient(False,"routed","UP","DORMANT")
        raw=await client.async_poll(False)
        network=n.network_values(raw)
        self.assertTrue(n.router_mode(network))
        self.assertTrue(network["wifi24_operational"]);self.assertFalse(network["wifi5_operational"])
        self.assertEqual(raw["client_list_status"],"available");self.assertEqual(raw["connected_clients_count"],1)
        self.assertEqual(raw["nat"]["port_mappings"],[])
        self.assertIn("Device/Hosts/Hosts",client.reads)
        self.assertIn(nat_data.PORT_MAPPINGS,client.reads)
        self.assertEqual(client.writes,[])
    async def test_unacknowledged_profile_and_radio_status_not_trusted(self):
        client=NativeClient(False,"routed","UP","UP")
        client.malformed.add(PROFILE)
        client.malformed.add(STATUS24)
        raw=await client.async_poll(False);network=n.network_values(raw)
        self.assertIsNone(network["mode"]);self.assertIsNone(network["wifi24_operational"])
        self.assertIsNone(network["wifi5_operational"])
        self.assertNotIn("Device/Hosts/Hosts",client.reads)
        self.assertIsNone(await client._get_verified_optional(PROFILE))
    async def test_every_main_radio_write_guard_and_capabilities(self):
        for legacy,profile in (("OFF","all_ports_bridged"),(True,"routed"),(False,None),
                               (False,"unrecognized"),("unknown","routed")):
            client=NativeClient(legacy,profile)
            with self.subTest(legacy=legacy,profile=profile):
                self.assertEqual(await client.async_wifi_capabilities(),{"router":False})
                with self.assertRaises(api.SagemcomError):
                    await client.async_set_wifi("wifi24_enable",False)
                self.assertEqual(await client.async_set_wifi_profile("wifi24","ssid","New example"),"bridge_mode")
                self.assertEqual(await client.async_set_wifi_profile("wifi24","password","DummySecret123"),"unavailable")
                self.assertEqual(await client.async_set_wifi_advanced("wifi24","security","WPA2_WPA3_PERSONAL",True),"bridge_mode")
                self.assertEqual(await client.async_set_wifi_advanced("wifi24","steering",True,True),"bridge_mode")
                self.assertEqual(client.writes,[])
    async def test_verified_router_writes_and_single_readback(self):
        client=NativeClient(False,"routed","UP","DOWN")
        with patch.object(api.asyncio,"sleep",AsyncMock()):
            caps=await client.async_wifi_capabilities()
            self.assertTrue(caps["router"])
            self.assertEqual(await client.async_set_wifi("wifi24_enable",False),False)
            self.assertEqual(await client.async_set_wifi_profile("wifi24","ssid","New example"),"applied")
            self.assertEqual(await client.async_set_wifi_advanced("wifi24","security","WPA2_WPA3_PERSONAL",True),"applied")
            self.assertEqual(await client.async_set_wifi_advanced("wifi24","steering",True,True),"applied")
        self.assertEqual(len(client.writes),5)
        self.assertEqual(client.writes[-2]["xpath"],RADIO24)
        self.assertIs(client.writes[-2]["parameters"]["value"],True)
        self.assertEqual(client.writes[0]["xpath"],RADIO24)
    async def test_do_not_enable_steering_after_failed_radio_readback(self):
        c=NativeClient(False,"routed")
        c.raw[RADIO5]=False
        actual=c._post
        async def ignore_write(actions,priority=False):
            response=await actual(actions,priority)
            c.raw[RADIO5]=False
            return response
        c._post=ignore_write
        with patch.object(api.asyncio,"sleep",AsyncMock()):
            self.assertEqual(await c.async_set_wifi_advanced("wifi24","steering",True,True),"uncertain")
        self.assertEqual([w["xpath"] for w in c.writes],[RADIO5])

    async def test_shared_password_requires_matching_active_profiles(self):
        c=NativeClient(False,"routed")
        c.raw[n.STEERING_PATHS[0]]=True
        self.assertEqual(await c.async_set_wifi_profile("shared","password","DummySecret123"),"unavailable")
        self.assertEqual(c.writes,[])
        c.raw[n.NETWORK_PATHS["wifi5_ssid"]]=c.raw[n.NETWORK_PATHS["wifi24_ssid"]]
        with patch.object(api.asyncio,"sleep",AsyncMock()):
            self.assertEqual(await c.async_set_wifi_profile("shared","password","DummySecret123"),"password_acknowledged")
        self.assertEqual(len({w["xpath"] for w in c.writes}),2)
        self.assertTrue(all(w["xpath"].endswith("/KeyPassphrase") for w in c.writes))

    async def test_password_unknown_firmware_active_steering_block(self):
        c=NativeClient(False,"routed")
        self.assertEqual(await c.async_set_wifi_profile("wifi24","password","DummySecret123"),"unavailable")
        c.raw[INFO+"SoftwareVersion"]="unverified"
        self.assertEqual(await c.async_set_wifi_profile("wifi24","ssid","New"),"unavailable")
        c.raw[INFO+"SoftwareVersion"]=api.VERIFIED_CONTROL_FIRMWARE
        c.raw[n.STEERING_PATHS[0]]=True
        self.assertEqual(await c.async_set_wifi_profile("wifi24","ssid","New"),"unavailable")
        self.assertEqual(c.writes,[])
    async def test_routed_legacy_contradiction_blocks_guest_nat(self):
        client=NativeClient("unknown","routed")
        with self.assertRaises(api.SagemcomError):await routed.read_snapshot(client)
        self.assertEqual(client.writes,[])

class HaControlEntryTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_switch_and_options_classes_with_synthetic_ha(self):
        # Isolated package names so no Home Assistant runtime or other model
        # test fixture is touched.
        def module(name,**attrs):
            m=types.ModuleType(name);m.__dict__.update(attrs);return m
        class Entity:
            def __init__(self,coordinator,desc):
                self.coordinator=coordinator;self.entity_description=desc
            @property
            def available(self):return self.coordinator.last_update_success
        class SwitchEntity:pass
        class Desc:
            def __init__(self,**kw):self.__dict__.update(kw)
        class BaseFlow:
            def async_show_menu(self,**kw):return {"type":"menu",**kw}
            def async_abort(self,**kw):return {"type":"abort",**kw}
        class Selector:
            def __init__(self,*args,**kwargs):pass
        pkg="bridgefixture.models.sagemcom_fast3896"
        modules={
            "bridgefixture":module("bridgefixture",__path__=[]),
            "bridgefixture.models":module("bridgefixture.models",__path__=[]),
            pkg:module(pkg,__path__=[str(ROOT)],Fast3896ConfigEntry=object),
            pkg+".entity":module(pkg+".entity",Fast3896Entity=Entity),
            pkg+".api":api,
            "bridgefixture.support_log":module("bridgefixture.support_log",record=MagicMock(),classify=lambda e:"sample"),
            "homeassistant":module("homeassistant",__path__=[]),
            "homeassistant.components":module("homeassistant.components",__path__=[]),
            "homeassistant.components.switch":module("homeassistant.components.switch",SwitchEntity=SwitchEntity,SwitchEntityDescription=Desc),
            "homeassistant.core":module("homeassistant.core",HomeAssistant=object,callback=lambda f:f),
            "homeassistant.helpers":module("homeassistant.helpers",__path__=[],entity_registry=MagicMock(),aiohttp_client=MagicMock()),
            "homeassistant.helpers.entity_platform":module("homeassistant.helpers.entity_platform",AddConfigEntryEntitiesCallback=object),
            "homeassistant.exceptions":module("homeassistant.exceptions",HomeAssistantError=ValueError),
            "homeassistant.config_entries":module("homeassistant.config_entries",ConfigFlow=BaseFlow,ConfigFlowResult=dict,OptionsFlow=BaseFlow),
            "homeassistant.const":module("homeassistant.const",CONF_HOST="host",CONF_PASSWORD="password",CONF_USERNAME="username",Platform=types.SimpleNamespace(BINARY_SENSOR="binary_sensor",SENSOR="sensor",SELECT="select",SWITCH="switch",BUTTON="button")),
            "homeassistant.helpers.selector":module("homeassistant.helpers.selector",BooleanSelector=Selector,NumberSelector=Selector,NumberSelectorConfig=dict,NumberSelectorMode=types.SimpleNamespace(BOX="box"),TextSelector=Selector,TextSelectorConfig=dict,TextSelectorType=types.SimpleNamespace(PASSWORD="password")),
            "voluptuous":module("voluptuous",Required=Selector,Optional=Selector,Schema=dict,In=lambda x:x),
        }
        with patch.dict(sys.modules,modules):
            switches=importlib.import_module(pkg+".switch")
            options=importlib.import_module(pkg+".options")
            for legacy,profile,expected in (("ON",None,"bridge"),("OFF","all_ports_bridged","bridge"),
                    (False,"routed","router"),("OFF",None,None),(False,"unknown",None)):
                network=n.network_values(raw_mode(legacy,profile,"DOWN","DOWN"))
                entry=types.SimpleNamespace(unique_id="synthetic")
                coord=types.SimpleNamespace(data={"network":network,"software_version":api.VERIFIED_CONTROL_FIRMWARE,"main_control_steering":False,"routed_controls":{"serial":"synthetic","guest_0":{"writable":True,"enabled":True}}},
                        last_update_success=True,config_entry=entry,client=types.SimpleNamespace(
                            async_set_wifi=AsyncMock(),async_set_wifi_profile=AsyncMock(),async_wifi_capabilities=AsyncMock()))
                entry.runtime_data=coord
                main=switches.WifiSwitch(coord,Desc(name="Wi-Fi 2,4 GHz",key="wifi24_control"),"wifi24_enable")
                guest=switches.GuestSwitch(coord,Desc(name="Vendég",key="guest0_control"),0)
                flow=options.Fast3896OptionsFlow();flow.config_entry=entry
                menu=await flow.async_step_init()
                allowed=expected=="router"
                self.assertEqual(main.available,allowed)
                self.assertEqual(guest.available,allowed)
                self.assertEqual("wifi24_ssid" in menu["menu_options"],allowed)
                self.assertEqual("guest24_ssid" in menu["menu_options"],allowed)
                if allowed:
                    self.assertIs(main.is_on,True)
                    self.assertIs(guest.is_on,True)
                else:
                    self.assertIsNone(main.is_on)
                    self.assertIsNone(guest.is_on)
                    if expected=="bridge":
                        self.assertIn("Bridge aktív",main._attr_name)
                    else:
                        self.assertIn("Üzemmód nem ismert",main._attr_name)
                    with self.assertRaises(ValueError):await main.async_turn_on()
                    with self.assertRaises(ValueError):await guest.async_turn_on()
                    self.assertEqual((await flow.async_step_wifi24_ssid({"confirm":True,"new_value":"New"}))["reason"],"wifi_router_only")
                    self.assertEqual((await flow.async_step_band_steering({"confirm":True,"new_value":True}))["reason"],"wifi_router_only")
                    coord.client.async_set_wifi.assert_not_awaited()
                    coord.client.async_set_wifi_profile.assert_not_awaited()
                    coord.client.async_wifi_capabilities.assert_not_awaited()
