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
ws=types.SimpleNamespace(websocket_command=websocket_command,require_admin=require_admin,async_response=lambda f:f,async_register_command=MagicMock())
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
    async def executor(fn,*args):return await asyncio.to_thread(fn,*args)
    return types.SimpleNamespace(data={},async_add_executor_job=executor,http=types.SimpleNamespace(async_register_static_paths=AsyncMock()),
        config_entries=types.SimpleNamespace(async_entries=lambda domain:[e for e in entries if e.domain==domain]),
        registry={},states={})

class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        front.panels.clear();front.removed.clear();panel.async_register_panel.reset_mock();ws.async_register_command.reset_mock();timers.clear()
    async def test_only_one_panel_and_last_entry_cleanup(self):
        a,b=entry("a","sagemcom_fast3896"),entry("b","kaon_pg2380g");h=hass([a,b])
        await asyncio.gather(dash.async_add_entry(h,a),dash.async_add_entry(h,b))
        panel.async_register_panel.assert_awaited_once()
        self.assertEqual(ws.async_register_command.call_count,3)
        h.http.async_register_static_paths.assert_awaited_once()
        self.assertTrue(front.panels["telekom-hgw-ont"]["require_admin"])
        dash.async_remove_entry(h,a);self.assertEqual(timers,[])
        dash.async_remove_entry(h,b);self.assertEqual(len(timers),1)
        await dash.async_add_entry(h,b);self.assertTrue(timers[0]["cancelled"])
        panel.async_register_panel.assert_awaited_once()
        dash.async_remove_entry(h,b);timers[-1]["fn"](NOW);self.assertNotIn("telekom-hgw-ont",front.panels)
        await dash.async_add_entry(h,b);self.assertEqual(panel.async_register_panel.await_count,2)
        h.http.async_register_static_paths.assert_awaited_once();self.assertEqual(ws.async_register_command.call_count,3)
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
class WifiSemanticLabels(unittest.TestCase):
    def test_exact_model_configured_vs_operational_labels(self):
        cases={
            "sagemcom_fast3896":("wifi24_control","network_wifi24_enable"),
            "kaon_cg3000":("wifi_24_status","wifi_24_channel"),
            "kaon_cg3006":("wifi_24_radio_status","wifi_24_interface_up"),
            "sagemcom_fast5670":("wifi_24_guest_enabled","wifi_24_status"),
            "sagemcom_fast5655v2":("wifi_24_guest_enabled","wifi_24_ap_status"),
            "technicolor_fga2233":("wifi_24_status","wifi_24_channel"),
            "vantiva_fga2235":("guest_24_ap_status","wifi_5_channel"),
            "kaon_pg2380g":("wifi_6_physical_radio_enabled","wifi_6_ssid_status"),
            "kaon_pg2390g":("wifi_5_ap_status","wifi_5_status"),
        }
        for migration,(configured,operational) in cases.items():
            e=entry("sample",migration)
            domain="switch" if migration=="sagemcom_fast3896" else "sensor"
            on=entity(e,configured,domain,name="Existing entity")
            op=entity(e,operational,name="Existing native status")
            on_result=data.describe_entity(on,e,state("on"))
            op_result=data.describe_entity(op,e,state("Dormant"))
            self.assertEqual(on_result["name"],"Existing entity (beállítás)",migration)
            self.assertEqual(on_result["entity_id"],on.entity_id)
            self.assertEqual(on_result["value"],"on")
            self.assertEqual(op_result["name"],"Existing native status",migration)
            self.assertEqual(op_result["value"],"Dormant")
            self.assertTrue(on_result["available"])
            # Existing control availability and unknown state remain intact.
            absent=data.describe_entity(on,e,state("unavailable"))
            self.assertFalse(absent["available"])
            self.assertEqual(absent["value"],"unavailable")
            # Already updated native entity names do not get a duplicate suffix.
            on.name="Existing entity (beállítás)"
            self.assertEqual(data.describe_entity(on,e,state("on"))["name"],on.name)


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

    def test_cm_version_and_steering_export(self):
        clean=importlib.import_module(pkg+".diagnostics").safe_technical_values
        self.assertEqual(clean("kaon_cg3006",{"cm_software_version":"1.01.41","firmware":"private"}),{"cm_software_version":"1.01.41"})
        self.assertEqual(clean("kaon_cg3006",{"cm_software_version":"private"}),{})
        self.assertEqual(clean("sagemcom_fast3896",{"main_control_steering":False,"network":{"wifi24_enable":True,"wifi5_enable":"private"}}),
                         {"wifi_24_steering_enabled":False,"wifi_24_radio_enabled":True})

    async def test_wifi_log_uses_fixed_names_only(self):
        support=importlib.import_module(pkg+".support_log")
        a=entry("a","kaon_cg3006");h=hass([a])
        class C:
            hass=h
            entry=a
            @support.log_operation("wifi")
            async def change(self,band,field,wanted):return "uncertain"
        await C().change(1,"password","NEVER_EXPORT")
        await C().change(0,"NEVER_EXPORT","NEVER_EXPORT")
        events=support.history(h,a)
        self.assertEqual(events[0]["operation"],"wifi_password_5")
        self.assertNotIn("operation",events[1])
        self.assertNotIn("NEVER_EXPORT",str(events))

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

class FaultReportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        front.panels.clear()
        self.a=entry("a","sagemcom_fast3896")
        self.b=entry("b","kaon_pg2380g")
        self.h=hass([self.a,self.b])
        self.saved={}
        saved=self.saved
        class Store:
            def __init__(self,hass,version,key,private=False,atomic_writes=False):
                assert private and atomic_writes and "synthetic" not in key
                self.key=key
            async def async_load(self):return saved.get(self.key)
            async def async_save(self,data):saved[self.key]=dict(data)
            async def async_remove(self):saved.pop(self.key,None)
        mod("homeassistant.helpers.storage",Store=Store)
        await dash.async_add_entry(self.h,self.a)
        self.conn=types.SimpleNamespace(user=types.SimpleNamespace(is_admin=True),send_result=MagicMock(),send_error=MagicMock())
    async def action(self,action,**kw):
        self.conn.send_result.reset_mock();self.conn.send_error.reset_mock()
        await dash.ws_fault_report(self.h,self.conn,{"id":1,"entry_id":"a","action":action,**kw})
        return self.conn.send_result.call_args.args[1] if self.conn.send_result.called else None
    async def test_optional_private_profile_edit_delete_and_isolation(self):
        c={"mt_id":"DEMO-ABC","name":"Example Person","address":"Example Street 4","phone":"+36000000000","email":"example@example.invalid"}
        self.assertEqual(await self.action("load"),{"contact":{}})
        self.assertEqual(await self.action("save",contact=c),{"contact":c})
        self.assertEqual(await self.action("load"),{"contact":c})
        self.assertEqual((await self.action("preview"))["includes_contact"],False)
        self.assertNotIn(c["name"],str(await self.action("preview")))
        p=await self.action("preview",include_contact=True)
        for val in c.values():self.assertIn(val,p["body"])
        self.assertEqual(p["recipient"],"ugyfelszolgalat@telekom.hu")
        self.assertNotIn(c["name"],str(dash.build_snapshot(self.h)))
        self.assertNotIn(c["name"],str(dash.build_diagnostics(self.h,self.a)))
        self.assertNotIn(c["name"],str(self.a.data)+str(self.a.options))
        # Entry exists but isn't registered: reject even for an admin.
        await dash.ws_fault_report(self.h,self.conn,{"id":2,"entry_id":"b","action":"load"})
        self.conn.send_error.assert_called_once()
        await dash.async_add_entry(self.h,self.b)
        self.conn.send_result.reset_mock()
        await dash.ws_fault_report(self.h,self.conn,{"id":3,"entry_id":"b","action":"load"})
        self.assertEqual(self.conn.send_result.call_args.args[1],{"contact":{}})
        self.assertEqual(await self.action("save",contact={"name":"Updated Example"}),{"contact":{"name":"Updated Example"}})
        self.assertEqual(await self.action("delete"),{"contact":{}})
        self.assertEqual(await self.action("load"),{"contact":{}})
        self.assertEqual(list(self.saved.values()),[{"contact":{},"dismissed":True}])
        self.assertEqual(await self.action("offer"),{"offer":False})
        await self.action("save",contact=c)
        import importlib
        await importlib.import_module(pkg).async_remove_entry(self.h,self.a)
        self.assertEqual(self.saved,{})
    async def test_nonadmin_and_bad_data(self):
        self.conn.user.is_admin=False
        for action in ("load","save","delete","preview","offer","dismiss"):
            with self.assertRaises(Unauthorized):
                await self.action(action,contact={"name":"not permitted"},include_contact=True)
        self.assertEqual(self.saved,{})
        self.conn.user.is_admin=True
        for contact in ({"invalid":"secret"},{"email":"bad\nheader"},{"name":"x"*121},{"mt_id":True}):
            self.assertIsNone(await self.action("save",contact=contact))
            self.conn.send_error.assert_called_once()
        self.assertEqual(self.saved,{})
    async def test_first_use_offer_is_per_entry_and_optional(self):
        self.assertEqual(await self.action("offer"),{"offer":True})
        self.assertEqual(self.saved,{})
        self.assertEqual(await self.action("dismiss"),{"offer":False})
        self.assertEqual(await self.action("offer"),{"offer":False})
        self.assertEqual(await self.action("load"),{"contact":{}})
        self.assertEqual(list(self.saved.values()),[{"contact":{},"dismissed":True}])
        await dash.async_add_entry(self.h,self.b)
        self.conn.send_result.reset_mock()
        await dash.ws_fault_report(self.h,self.conn,{"id":2,"entry_id":"b","action":"offer"})
        self.assertEqual(self.conn.send_result.call_args.args[1],{"offer":True})
        await dash.ws_fault_report(self.h,self.conn,{"id":3,"entry_id":"b","action":"save","contact":{"name":"Example Person"}})
        await dash.ws_fault_report(self.h,self.conn,{"id":4,"entry_id":"b","action":"offer"})
        self.assertEqual(self.conn.send_result.call_args.args[1],{"offer":False})
        self.assertEqual(await self.action("offer"),{"offer":False})
    async def test_report_exact_measurements_and_adversarial_values(self):
        from custom_components.telekom_hgw_ont.fault_report import build_report
        from custom_components.telekom_hgw_ont.support_log import record
        raw={"software_version":"FAST3896_MAGYAR_sw23.83.19.23q-10","cable_link":True,"network_access":"Denied",
             "downstreams":[{"id":1,"frequency_mhz":378,"power_dbmv":3.4,"snr_db":41,"locked":True,
                              "type":"SC-QAM","password":"DO_NOT_EXPORT"},
                             {"id":"192.0.2.99","power_dbmv":"SECRET-STRING","snr_db":-1,"locked":False}],
             "upstreams":[{"docsis":"3.1","id":3,"power_dbmv":110,"locked":True}],
             "connected_clients":[{"hostname":"DO_NOT_EXPORT","mac":"02:00:00:00:00:01"}],
             "log_tail":["raw log DO_NOT_EXPORT 192.0.2.99"],"ssid":"DO_NOT_EXPORT","device_id":"DO_NOT_EXPORT",
             "wan_status":"DO_NOT_EXPORT 192.0.2.99"}
        self.a.runtime_data.data=raw
        record(self.h,self.a,"poll","timeout")
        r=build_report(self.h,self.a,now=NOW+timedelta(seconds=30))["body"]
        self.assertIn("FAST3896_MAGYAR_sw23.83.19.23q-10",r)
        self.assertIn("1 | 378 | 3.4 | 41 | igen",r)
        self.assertIn("3 | — | — | — | igen",r)
        self.assertIn("HGW-101",r)
        self.assertIn("network_access: Denied",r)
        for bad in ("DO_NOT_EXPORT","SECRET-STRING","192.0.2.99","02:00:00:00:00:01","NeverDumpMe123","synthetic-a","110 |"):
            self.assertNotIn(bad,r)
        stale=build_report(self.h,self.a,now=NOW+timedelta(seconds=1900))["body"]
        self.assertIn("30 percnél régebbi",stale);self.assertIn("korábbi mérés",stale)
        self.a.runtime_data.last_update_success=False
        self.assertIn("sikertelen",build_report(self.h,self.a,now=NOW+timedelta(seconds=30))["body"])
        self.a.options["factory_reset_pending"]=True
        self.assertNotIn("1 | 378",build_report(self.h,self.a,now=NOW)["body"])
        self.a.options["factory_reset_pending"]=False
        self.a.runtime_data.last_successful_poll=None
        self.assertNotIn("1 | 378",build_report(self.h,self.a,now=NOW)["body"])
        self.b.runtime_data.data={"firmware":"MT-MD6-t1","pon_status":"UP","rx_power":-21.4,"tx_power":2.1,"voltage":3.3,"temperature":31.2}
        pon=build_report(self.h,self.b,now=NOW)["body"]
        self.assertIn("-21.4 dBm",pon);self.assertIn("2.1 dBm",pon);self.assertIn("3.3 V",pon)
        self.b.runtime_data.data["rx_power"]=-2147483648
        self.assertNotIn("-2147483648",build_report(self.h,self.b,now=NOW)["body"])
        pg=entry("pg","kaon_pg2390g",{"rx_power_raw":-123,"temperature_raw":99})
        self.assertNotIn("-123",build_report(self.h,pg,now=NOW)["body"])

class CompleteDocsisDiagnostics(unittest.IsolatedAsyncioTestCase):
    async def test_all_3896_channels_and_no_secrets_in_export(self):
        diag=importlib.import_module(pkg+".diagnostics")
        raw={"downstreams":[{"id":i,"docsis":"3.0","locked":True,"frequency_mhz":370+i*8,
                 "power_dbmv":3.4,"snr_db":41.2,"modulation":"Qam256","corrected":123,"uncorrectable":0,
                 "ssid":"SECRET-SSID","token":"SECRET-TOKEN","type":"02:00:00:00:00:01"} for i in range(1,25)]
                 +[{"id":159,"docsis":"3.1","locked":True,"power_dbmv":4.3,"snr_db":41,"modulation_31":"1024QAM","profile_id_31":"1"},
                   {"id":160,"docsis":"3.1","locked":True,"power_dbmv":2.2,"snr_db":39,"modulation":"SECRET-TOKEN","profile_id_31":"192.0.2.10"}],
             "upstreams":[{"id":i,"docsis":"3.0","locked":True,"frequency_mhz":20+i*4,"power_dbmv":44+i,"modulation":"QAM64"}
                          for i in range(1,7)]+[{"id":7,"docsis":"3.1","locked":True,"power_dbmv":110,"snr_db":42}],
             "client_mac":"02:00:00:00:00:01","serial":"SERIAL-PRIVATE"}
        a=entry("a","sagemcom_fast3896",raw);h=hass([a])
        r=await diag.async_get_config_entry_diagnostics(h,a);channels=r["docsis_channels"]
        self.assertEqual(channels["last_success"],NOW.isoformat());self.assertEqual(channels["freshness"],"stale")
        groups=channels["groups"]
        self.assertEqual({k:len(v) for k,v in groups.items()},{"ds30":24,"ds31":2,"us30":6,"us31":1})
        self.assertEqual(groups["ds30"][0],{"id":1,"frequency_mhz":378,"power_dbmv":3.4,"snr_db":41.2,"corrected":123,"uncorrectable":0,"locked":True,"modulation":"QAM256"})
        self.assertEqual(groups["ds31"][0]["modulation_31"],"QAM1024")
        self.assertEqual(groups["ds31"][0]["profile_id_31"],1)
        self.assertNotIn("modulation",groups["ds31"][1]);self.assertNotIn("profile_id_31",groups["ds31"][1])
        self.assertNotIn("power_dbmv",groups["us31"][0]);self.assertNotIn("snr_db",groups["us31"][0])
        for secret in ("SECRET-SSID","SECRET-TOKEN","192.0.2.10","02:00:00:00:00:01","SERIAL-PRIVATE"):
            self.assertNotIn(secret,str(r))
        await dash.async_add_entry(h,a)
        conn=types.SimpleNamespace(user=types.SimpleNamespace(is_admin=True),send_result=MagicMock(),send_error=MagicMock())
        dash.ws_support_export(h,conn,{"id":1,"entry_id":"a"})
        self.assertEqual(conn.send_result.call_args.args[1],r)
        a.options["factory_reset_pending"]=True
        p=diag.build_diagnostics(h,a)["docsis_channels"]
        self.assertEqual(p["freshness"],"pending");self.assertIsNone(p["last_success"]);self.assertFalse(any(p["groups"].values()))
    async def test_both_kaon_cable_layouts_and_pon_unchanged(self):
        diag=importlib.import_module(pkg+".diagnostics")
        for model in ("kaon_cg3000","kaon_cg3006"):
            raw={"ds30_table":[{"index":1,"id":"2","locked":True,"frequency_mhz":418,"power_dbmv":1.3,"snr_db":39,
                              "type":"SC-QAM Downstream","width_mhz":8,"modulation":"QAM256",
                              "phy":"SECRET","uncorrectable":2,"corrected":10},
                             {"index":2,"id":0,"locked":False,"frequency_mhz":0,"power_dbmv":-51.3,"snr_db":0,"type":"SC-QAM Downstream"}],
                "ds31_table":[{"id":160,"locked":True,"type":"OFDM Downstream","frequency_mhz":737,"power_dbmv":2.2,"snr_db":40}],
                "us_table":[{"index":1,"id":1,"locked":True,"type":"SC-QAM Upstream","power_dbmv":45.3,"modulation_profile":"2"},
                            {"id":8,"locked":True,"type":"OFDMA Upstream","power_dbmv":42.5,"modulation_profile":"QPSK"}],
                "last_success":NOW.isoformat()}
            a=entry(model,model,raw);h=hass([a]);a.runtime_data.last_successful_poll=None
            r=diag.build_diagnostics(h,a)["docsis_channels"]
            self.assertEqual(r["last_success"],NOW.isoformat())
            self.assertEqual(r["groups"]["ds30"][0]["id"],2)
            self.assertEqual(r["groups"]["ds30"][0]["uncorrectable"],2)
            self.assertNotIn("power_dbmv",r["groups"]["ds30"][1]);self.assertNotIn("snr_db",r["groups"]["ds30"][1])
            self.assertEqual(r["groups"]["ds31"][0]["power_dbmv"],2.2)
            self.assertEqual(r["groups"]["us30"][0]["modulation_profile"],2)
            self.assertEqual(r["groups"]["us31"][0]["modulation_profile"],"QPSK")
            self.assertNotIn("SECRET",str(r))
            a.runtime_data.data.pop("last_success")
            missing=diag.build_diagnostics(h,a)["docsis_channels"]
            self.assertEqual(missing["freshness"],"missing");self.assertIsNone(missing["last_success"])
        pon=entry("p","kaon_pg2380g",{"rx_power":-21})
        report=diag.build_diagnostics(hass([pon]),pon)
        self.assertNotIn("docsis_channels",report);self.assertEqual(report["data"]["rx_power"],-21)

class BridgeIssuePanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_ha_entities_cannot_expose_bridge_radio_controls(self):
        a=entry("bridge-issue","sagemcom_fast3896",{
            "network":{"mode":"bridge","bridge_mode":"ON","legacy_mode":"router","profile_mode":"bridge",
                       "wifi24_enable":True,"wifi5_enable":True,"wifi24_operational":False,"wifi5_operational":None,
                       "wifi24_status":"DOWN","wifi5_status":"SECRET 192.0.2.10"},
            "status":"OPERATIONAL","client_list_status":"available","connected_clients":[{"hostname":"DO_NOT_SHOW"}],
            "connected_clients_count":1,"nat":{"port_mappings":[{"description":"DO_NOT_SHOW"}]}})
        a.runtime_data.last_successful_poll=datetime.now(timezone.utc)
        h=hass([a])
        switches=[entity(a,"wifi24_control","switch"),entity(a,"wifi5_control","switch"),entity(a,"guest0_control","switch")]
        bridge=entity(a,"network_bridge_mode")
        wifi24=entity(a,"network_wifi24_enable")
        wifi5=entity(a,"network_wifi5_enable")
        docsis=entity(a,"docsis_status")
        h.registry={a.entry_id:[*switches,bridge,wifi24,wifi5,docsis]}
        h.states={e.entity_id:state("on") for e in switches}
        h.states.update({bridge.entity_id:state("OFF"),wifi24.entity_id:state("True"),
                         wifi5.entity_id:state("True"),docsis.entity_id:state("OPERATIONAL")})
        await dash.async_add_entry(h,a)
        panel=dash.build_snapshot(h)["entries"][0]
        items={i["key"]:i for i in panel["entities"]}
        for key in ("wifi24_control","wifi5_control","guest0_control"):
            self.assertFalse(items[key]["available"]);self.assertIsNone(items[key]["value"])
        self.assertEqual(items["network_bridge_mode"]["value"],"ON")
        self.assertIs(items["network_wifi24_enable"]["value"],False)
        self.assertIsNone(items["network_wifi5_enable"]["value"])
        self.assertFalse(items["network_wifi5_enable"]["available"])
        self.assertEqual(items["docsis_status"]["value"],"OPERATIONAL")
        self.assertIsNone(panel["nat_rules"])
        self.assertEqual(panel["clients"],{"status":"unavailable","rows":[]})
        self.assertNotIn("DO_NOT_SHOW",str(panel))
        diagnostics=dash.build_diagnostics(h,a)
        self.assertEqual(diagnostics["cable_router_mode"]["mode"],"bridge")
        self.assertEqual(diagnostics["cable_router_mode"]["legacy_mode"],"router")
        self.assertEqual(diagnostics["cable_router_mode"]["profile_mode"],"bridge")
        self.assertIs(diagnostics["cable_router_mode"]["wifi24_operational"],False)
        self.assertNotIn("192.0.2.10",str(diagnostics))
        # Confirm actual router profile remains available; other DOCSIS rows unchanged.
        a.runtime_data.data["network"].update(mode="router",bridge_mode="OFF",profile_mode="router",wifi24_operational=True)
        changed=dash.build_snapshot(h)["entries"][0]
        controls=[i for i in changed["entities"] if i["domain"]=="switch"]
        self.assertTrue(all(i["available"] for i in controls))
        self.assertEqual(changed["clients"]["status"],"available")
        self.assertIsNotNone(changed["nat_rules"])
