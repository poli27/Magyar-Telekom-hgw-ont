"""Public HA custom-panel and websocket lifecycle with offline HA API stubs."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import importlib,sys,types,unittest,asyncio
from unittest.mock import AsyncMock,MagicMock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def mod(name,**attrs):
    m=types.ModuleType(name);m.__dict__.update(attrs);sys.modules[name]=m;return m
class Unauthorized(Exception):pass
def require_admin(fn):
    def wrapper(hass,conn,msg):
        if not conn.user.is_admin:raise Unauthorized()
        return fn(hass,conn,msg)
    return wrapper
def websocket_command(schema):
    def wrapper(fn):fn.schema=schema;return fn
    return wrapper

class MockFrontend:
    def __init__(self):self.panels={};self.removed=[]
    def async_panel_exists(self,hass,path):return path in self.panels
    def async_remove_panel(self,hass,path,**kw):self.removed.append(path);self.panels.pop(path,None)

front=MockFrontend()
def register_panel(hass,**kw):
    if kw["frontend_url_path"] in front.panels:raise ValueError()
    front.panels[kw["frontend_url_path"]]=kw
async def register_panel_async(hass,**kw):register_panel(hass,**kw)
panel=types.SimpleNamespace(async_register_panel=AsyncMock(side_effect=register_panel_async))
ws=types.SimpleNamespace(websocket_command=websocket_command,require_admin=require_admin,async_register_command=MagicMock())
timers=[]
def call_later(hass,seconds,fn):
    item={"fn":fn,"cancelled":False};timers.append(item)
    return lambda:item.update(cancelled=True)
registry=types.SimpleNamespace(async_get=lambda hass:hass.registry,async_entries_for_config_entry=lambda reg,id:reg.get(id,[]))
mod("homeassistant")
mod("homeassistant.config_entries",ConfigEntry=object)
mod("homeassistant.core",callback=lambda fn:fn,HomeAssistant=object)
mod("homeassistant.exceptions",ConfigEntryError=ValueError)
mod("homeassistant.components",frontend=front,panel_custom=panel,websocket_api=ws)
mod("homeassistant.components.http",StaticPathConfig=lambda url,path,cache:(url,path,cache))
mod("homeassistant.helpers",entity_registry=registry)
mod("homeassistant.helpers.event",async_call_later=call_later)

pkg="custom_components.telekom_hgw_ont"
dash=importlib.import_module(pkg+".dashboard")
data=importlib.import_module(pkg+".dashboard_data")
DOMAIN="telekom_hgw_ont"
NOW=datetime(2026,1,1,tzinfo=timezone.utc)

def entry(id,model,raw=None,pending=False):
    coord=types.SimpleNamespace(data=raw or {},last_update_success=True,last_successful_poll=NOW)
    return types.SimpleNamespace(entry_id=id,unique_id="synthetic-"+id,domain=DOMAIN,title="Modem "+id,data={"modem_model":model,"password":"NeverDumpMe123","fingerprint":"f"*64},options={"factory_reset_pending":pending},runtime_data=coord)
def entity(e,key,domain="sensor",name="Sample",other=False,hidden=False,entityid=None):
    pref=e.unique_id if e.data["modem_model"]=="sagemcom_fast3896" else e.entry_id
    return types.SimpleNamespace(entity_id=entityid or domain+"."+e.entry_id+"_"+key,unique_id=pref+"_"+key,
        config_entry_id=e.entry_id,platform="other" if other else DOMAIN,disabled_by="user" if hidden else None,
        name=name,original_name=None,device_id="device"+e.entry_id)
def state(val,**attrs):return types.SimpleNamespace(state=val,attributes=attrs)
def hass(entries):
    return types.SimpleNamespace(data={},http=types.SimpleNamespace(async_register_static_paths=AsyncMock()),
        config_entries=types.SimpleNamespace(async_entries=lambda domain:[e for e in entries if e.domain==domain]),
        registry={},states={})

class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        front.panels.clear();front.removed.clear();panel.async_register_panel.reset_mock();ws.async_register_command.reset_mock();timers.clear()
    async def test_only_one_panel_and_last_entry_cleanup(self):
        a,b=entry("a","sagemcom_fast3896"),entry("b","kaon_pg2380g");h=hass([a,b])
        await asyncio.gather(dash.async_add_entry(h,a),dash.async_add_entry(h,b))
        panel.async_register_panel.assert_awaited_once()
        ws.async_register_command.assert_called_once()
        h.http.async_register_static_paths.assert_awaited_once()
        self.assertTrue(front.panels["telekom-hgw-ont"]["require_admin"])
        dash.async_remove_entry(h,a);self.assertEqual(timers,[])
        dash.async_remove_entry(h,b);self.assertEqual(len(timers),1)
        await dash.async_add_entry(h,b);self.assertTrue(timers[0]["cancelled"])
        panel.async_register_panel.assert_awaited_once()
        dash.async_remove_entry(h,b);timers[-1]["fn"](NOW);self.assertNotIn("telekom-hgw-ont",front.panels)
        await dash.async_add_entry(h,b);self.assertEqual(panel.async_register_panel.await_count,2)
        h.http.async_register_static_paths.assert_awaited_once();ws.async_register_command.assert_called_once()
    async def test_preserve_existing_sidebar_route(self):
        a=entry("a","sagemcom_fast3896");h=hass([a])
        existing={"owner":"unrelated"};front.panels["telekom-hgw-ont"]=existing
        await dash.async_add_entry(h,a)
        self.assertIs(front.panels["telekom-hgw-ont"],existing)
        self.assertIn("telekom-hgw-ont-modems",front.panels)
        dash.async_remove_entry(h,a);timers[-1]["fn"](NOW)
        self.assertIs(front.panels["telekom-hgw-ont"],existing)
    async def test_registry_binding_rename_pending_and_authorization(self):
        a=entry("a","sagemcom_fast3896",{"downstreams":[{"id":1,"locked":True,"docsis":"3.0","power_dbmv":3.4,"snr_db":41,"password":"DONTDUMP"}],"wifi_password":"DONTDUMP"})
        b=entry("b","kaon_pg2380g",pending=True)
        h=hass([a,b])
        good=entity(a,"ds_power_min",entityid="sensor.custom_user_name")
        bad=entity(a,"wifi_password");external=entity(a,"other",other=True);hidden=entity(a,"memory_used",hidden=True)
        change=entity(b,"wifi_24_radio_switch","switch")
        h.registry={"a":[good,bad,external,hidden,change],"b":[change]}
        h.states={good.entity_id:state("3.4",unit_of_measurement="dBmV"),bad.entity_id:state("DONTDUMP"),change.entity_id:state("on")}
        await dash.async_add_entry(h,a);await dash.async_add_entry(h,b)
        result=dash.build_snapshot(h)
        rows=result["entries"];self.assertEqual(len(rows),2)
        self.assertEqual([x["entity_id"] for x in rows[0]["entities"]],["sensor.custom_user_name"])
        self.assertFalse(rows[1]["entities"][0]["available"])
        for secret in ("DONTDUMP","NeverDumpMe123","password","fingerprint"):self.assertNotIn(secret,str(result))
        conn=types.SimpleNamespace(user=types.SimpleNamespace(is_admin=False),send_result=MagicMock())
        with self.assertRaises(Unauthorized):dash.ws_snapshot(h,conn,{"id":7})
        conn.send_result.assert_not_called();conn.user.is_admin=True
        dash.ws_snapshot(h,conn,{"id":7});conn.send_result.assert_called_once()
        dash.async_remove_entry(h,b);self.assertEqual(len(dash.build_snapshot(h)["entries"]),1)

class DataTests(unittest.TestCase):
    def test_channels_split_signal_and_no_placeholder(self):
        raw={"downstreams":[{"docsis":"3.0","id":1,"locked":True,"power_dbmv":3.4,"snr_db":35},
                            {"docsis":"3.1","id":2,"locked":True,"power_dbmv":-9,"snr_db":40}],
             "upstreams":[{"docsis":"3.1","id":3,"locked":True,"power_dbmv":110},
                          {"docsis":"3.0","id":4,"locked":False,"power_dbmv":12,"frequency_mhz":42}]}
        groups=data.channel_rows(raw,"sagemcom_fast3896")
        self.assertEqual(groups["ds30"][0]["snr_db"],35)
        self.assertEqual(groups["ds31"][0]["power_dbmv"],-9)
        self.assertIsNone(groups["us31"][0]["power_dbmv"])
        self.assertIsNone(groups["us30"][0]["power_dbmv"])
        kaon=data.channel_rows({"ds30_table":[{"type":"SC-QAM","id":1}],"usr":[]},"kaon_cg3000")
        self.assertEqual(kaon["ds30"][0]["id"],1)
    def test_freshness_stale_failed_pending_and_no_timestamp(self):
        coord=types.SimpleNamespace(last_successful_poll=NOW-timedelta(seconds=1800),last_update_success=True)
        self.assertEqual(data.freshness(coord,{},now=NOW)["status"],"stale")
        coord.last_successful_poll=NOW-timedelta(seconds=90);coord.last_update_success=False
        self.assertEqual(data.freshness(coord,{},now=NOW)["status"],"failed")
        self.assertEqual(data.freshness(coord,{},pending=True,now=NOW)["status"],"pending")
        coord.last_successful_poll=None
        self.assertEqual(data.freshness(coord,{},now=NOW)["status"],"missing")
    def test_interfaces_events_measurements(self):
        raw={"net_port1_status":"Connected","net_port1_speed":1000,"net_port1_rx_bytes":100000,"net_port1_password":"no",
             "log_tail":["Ranging failure","password=NO","secret token=NO"],"power_sensors":[{"name":"Power","voltage_v":12.2}]}
        self.assertEqual(data.interfaces(raw)[0]["speed"],1000)
        self.assertEqual(data.documents_log(raw),["Ranging failure"])
        self.assertEqual(data.measurements(raw)[0]["value"],12.2)
        self.assertNotIn("password",str(data.interfaces(raw)))
if __name__=="__main__":unittest.main()
