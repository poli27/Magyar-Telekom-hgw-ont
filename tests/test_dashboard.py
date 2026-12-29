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
        self.assertEqual(ws.async_register_command.call_count,2)
        h.http.async_register_static_paths.assert_awaited_once()
        self.assertTrue(front.panels["telekom-hgw-ont"]["require_admin"])
        dash.async_remove_entry(h,a);self.assertEqual(timers,[])
        dash.async_remove_entry(h,b);self.assertEqual(len(timers),1)
        await dash.async_add_entry(h,b);self.assertTrue(timers[0]["cancelled"])
        panel.async_register_panel.assert_awaited_once()
        dash.async_remove_entry(h,b);timers[-1]["fn"](NOW);self.assertNotIn("telekom-hgw-ont",front.panels)
        await dash.async_add_entry(h,b);self.assertEqual(panel.async_register_panel.await_count,2)
        h.http.async_register_static_paths.assert_awaited_once();self.assertEqual(ws.async_register_command.call_count,2)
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


class ClientPrivacy(unittest.IsolatedAsyncioTestCase):
    async def test_native_client_rows_admin_only_and_no_diagnostics(self):
        row={"hostname":"EXAMPLE-LAN","ipv4":"192.0.2.10","mac":"02:00:00:00:00:01","interface":"Ethernet Port1","online":True,"ipv6":"2001:db8::1","password":"DONTDUMP","unexpected":"DONTDUMP"}
        raw={"connected_clients":[row],"client_list_status":"available","connected_clients_count":1}
        a=entry("a","technicolor_fga2233",raw)
        h=hass([a])
        await dash.async_add_entry(h,a)
        snap=dash.build_snapshot(h)["entries"][0]["clients"]
        self.assertIn(snap["status"],("available","stale"))
        self.assertEqual(snap["online_count"],1)
        self.assertEqual(snap["rows"][0]["hostname"],"EXAMPLE-LAN")
        self.assertNotIn("DONTDUMP",str(snap))
        conn=types.SimpleNamespace(user=types.SimpleNamespace(is_admin=False),send_result=MagicMock())
        with self.assertRaises(Unauthorized):dash.ws_snapshot(h,conn,{"id":1})
        conn.send_result.assert_not_called()
        diag=importlib.import_module(pkg+".diagnostics")
        exported=await diag.async_get_config_entry_diagnostics(h,a)
        self.assertNotIn("EXAMPLE-LAN",str(exported))
        self.assertNotIn("192.0.2.10",str(exported))
        self.assertNotIn("connected_clients",str(exported))
        self.assertEqual(data.client_snapshot(raw,"sagemcom_fast5655v2",{"status":"fresh"})["status"],"unsupported")
        self.assertEqual(data.client_snapshot(raw,"vantiva_fga2235",{"status":"fresh"},True)["status"],"unavailable")
        self.assertEqual(data.client_snapshot({"client_list_status":"available","connected_clients":[]},"vantiva_fga2235",{"status":"fresh"}),{"status":"available","rows":[],"online_count":0})


class SupportPrivacy(unittest.IsolatedAsyncioTestCase):
    async def test_redacted_export_admin_only_and_entry_isolation(self):
        support=importlib.import_module(pkg+".support_log")
        diag=importlib.import_module(pkg+".diagnostics")
        secrets=("SECRET-SSID","token-bad","192.0.2.10","02:00:00:00:00:01","SERIAL-PRIVATE")
        a=entry("private-entry-a","sagemcom_fast3896",{"firmware":"FAST3896_MAGYAR_sw23.83.19.23q-10","software_version":secrets[0],
            "hardware_version":secrets[4],"docsis_status":secrets[1],"ds_locked":26,"rx_power":secrets[2],
            "pon_status":secrets[3],"wifi_24_radio_enabled":True,"uptime":60,"connected_clients":[{"hostname":secrets[0]}],
            "last_success":"2026-01-02T03:04:05+00:00","log_tail":[secrets[4]],"last_successful_poll":secrets[1]})
        b=entry("private-entry-b","kaon_pg2390g",{"firmware":"1.0.6","uptime":22})
        h=hass([a,b])
        support.record(h,a,"poll","timeout");support.record(h,b,"wifi","auth")
        report=await diag.async_get_config_entry_diagnostics(h,a)
        self.assertEqual(report["data"]["firmware"],"FAST3896_MAGYAR_sw23.83.19.23q-10")
        self.assertEqual(report["data"]["ds_locked"],26);self.assertEqual(len(report["support_events"]),1)
        self.assertEqual(report["support_events"][0]["reason"],"timeout")
        for secret in (*secrets,"private-entry-a","private-entry-b","NeverDumpMe123","f"*64):
            self.assertNotIn(secret,str(report))
        await dash.async_add_entry(h,a)
        conn=types.SimpleNamespace(user=types.SimpleNamespace(is_admin=False),send_result=MagicMock(),send_error=MagicMock())
        with self.assertRaises(Unauthorized):dash.ws_support_export(h,conn,{"id":1,"entry_id":a.entry_id})
        conn.send_result.assert_not_called();conn.user.is_admin=True
        dash.ws_support_export(h,conn,{"id":2,"entry_id":b.entry_id})
        conn.send_error.assert_called_once();conn.send_result.assert_not_called()
        dash.ws_support_export(h,conn,{"id":3,"entry_id":a.entry_id})
        self.assertEqual(conn.send_result.call_args.args[1],report)
        for i in range(support.MAX_EVENTS+10):support.record(h,a,"poll","success")
        self.assertEqual(len(support.history(h,a)),support.MAX_EVENTS)
        self.assertEqual(support.history(h,b)[0]["reason"],"auth")
        support.clear(h,a);self.assertEqual(support.history(h,a),[])
        self.assertEqual(len(support.history(h,b)),1)

    async def test_runtime_operation_records_only_safe_outcome(self):
        support=importlib.import_module(pkg+".support_log")
        a=entry("a","kaon_pg2390g");h=hass([a])
        class C:
            hass=h
            entry=a
            @support.log_operation("wifi")
            async def fail(self,*args,**kw):
                raise ConnectionRefusedError("private credentials and 192.0.2.10")
            @support.log_operation("poll")
            async def good(self):return {"private":"do not export"}
        c=C()
        with self.assertRaises(ConnectionRefusedError):await c.fail("PRIVATE")
        await c.good()
        events=support.history(h,a)
        self.assertEqual([e["reason"] for e in events],["refused","success"])
        for secret in ("PRIVATE","credentials","192.0.2.10","do not export"):self.assertNotIn(secret,str(events))

class LeaseActivity(unittest.TestCase):
    def test_lease_only_models_no_false_online_count(self):
        raw={"connected_clients":[{"hostname":"Example","online":None}],"client_list_status":"available"}
        for model in ("kaon_cg3000","kaon_cg3006"):
            snap=data.client_snapshot(raw,model,{"status":"fresh"})
            self.assertEqual(snap["status"],"available");self.assertIsNone(snap["online_count"])
            self.assertIsNone(snap["rows"][0]["online"])
