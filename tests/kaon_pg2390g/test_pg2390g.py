import importlib,sys,types,pathlib,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"kaon_pg2390g"
pkg=types.ModuleType("kaon_pg2390g");pkg.__path__=[str(ROOT)];sys.modules[pkg.__name__]=pkg
api=importlib.import_module("kaon_pg2390g.api")
class Test(unittest.TestCase):
 def setUp(self):self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64,expected_id="serialtest")
 def test_login_logout(self):
  with patch.object(self.c,"_http",return_value={"token_type":"bearer","access_token":"syntheticToken","expires_in":300}) as h:
   self.c._login();self.assertEqual(self.c._token,"syntheticToken")
   self.c.close();self.assertIsNone(self.c._token)
   self.assertEqual(h.call_args_list[-1].args,("DELETE",api.AUTH,{}))
 def test_wrong_device_guard(self):
  common={"ModelName":"Kaon PG2390G"};dashboard={"RouterStatus":{"ModelName":"Kaon PG2390G","SerialNumber":"SERIALTEST"}}
  with patch.object(self.c,"_get",side_effect=[common,dashboard]):self.assertEqual(self.c._identify()[0],common)
  dashboard["RouterStatus"]["SerialNumber"]="UnrelatedSerial"
  with patch.object(self.c,"_get",side_effect=[common,dashboard]):
   with self.assertRaises(api.KaonError):self.c._identify()
 def test_whitelist(self):
  with self.assertRaises(api.FormUnavailable):self.c._get("/api/int/other")
 def test_offline_optical_no_false_zero(self):
  common={"ModelName":"Kaon PG2390G"}
  dashboard={"RouterStatus":{"ModelName":"Kaon PG2390G","SerialNumber":"SERIALTEST"},"OntInformation":{"SendingStatus":"Down","Temperature":0,"Voltage":0,"RxPower":0,"TxPower":0}}
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(common,dashboard)),patch.object(self.c,"_optional",return_value=None):
   out=self.c.poll();self.assertEqual(out["pon_status"],"Down")
   for k in ("temperature","voltage","rx_power","tx_power"):self.assertNotIn(k,out)
 def test_no_secret_in_wifi_state(self):
  mains=[{"SSID":"Mock","Password":"SECRET123","ModeEnabled":"WPA2-Personal","Enable":1,"RadioEnable":1},{}]
  out=self.c._wifi_state({"isBridge":False},{},mains,{"Enabled":1,"Password":"DIFFERENTSECRET"})
  self.assertNotIn("SECRET123",repr(out));self.assertNotIn("DIFFERENTSECRET",repr(out))
if __name__=="__main__":unittest.main()

class TestWrites(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64)
  self.common={"ModelName":"Kaon PG2390G"}
  self.dash={"Wan":{"isBridge":False},"Wifi":{}}
  self.data={api.MAIN[0]:{"SSID":"Mock","Password":"SampleWifi123","ModeEnabled":"WPA2-WPA3-Personal","ModesAvailable":{"WPA2-Personal":1,"WPA3-Personal":1,"WPA2-WPA3-Personal":1,"WPA3-Personal-Compatibility":0},"Enable":1},
             api.MAIN[1]:{"SSID":"Mock5","Password":"SampleWifi123","ModeEnabled":"WPA2-WPA3-Personal","ModesAvailable":{"WPA2-Personal":1,"WPA3-Personal":1,"WPA2-WPA3-Personal":1},"Enable":1},
             api.STEER:{"Enabled":0},api.DMZ:{"Enable":0,"DestIP":""},api.NAT:[],api.LAN4:{"IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}}
 def test_ui_flags_default_guard(self):
  with patch.object(api,"STEERING_VERIFIED",False),patch.object(api,"WIFI_FIELDS",frozenset()):
   state=self.c._wifi_state(self.dash["Wan"],{},[self.data[api.MAIN[0]],self.data[api.MAIN[1]]],self.data[api.STEER])
  self.assertFalse(state["wifi_24_profile_writable"])
  self.assertFalse(state["wifi_24_radio_writable"])
  self.assertFalse(state["wifi_24_steering_writable"])
 def test_profile_write_readback_no_retry(self):
  def http(method,path,payload):
   self.data[path].update(payload)
  with patch.object(api,"WIFI_FIELDS",frozenset({"SSID","Password","ModeEnabled","Enable"})),patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=http) as called,patch.object(api.time,"sleep"):
   self.assertTrue(self.c.change_wifi(0,"security","WPA3-Personal"))
   called.assert_called_once_with("PATCH",api.MAIN[0],{"ModeEnabled":"WPA3-Personal"})
   self.assertEqual(self.data[api.MAIN[0]]["Password"],"SampleWifi123")
   with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"security","WPA3-Personal-Compatibility")
 def test_profile_failure_uncertain(self):
  with patch.object(api,"WIFI_FIELDS",frozenset({"SSID"})),patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=api.KaonError()) as called:
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"ssid","MockNew")
   called.assert_called_once()
 def test_dmz_confirm_readback(self):
  def http(method,path,payload):self.data[path].update(payload)
  with patch.object(api,"DMZ_VERIFIED",True),patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=http) as called:
   with self.assertRaises(api.FormUnavailable):self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},False)
   called.assert_not_called()
   self.assertTrue(self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},True))
   called.assert_called_once_with("PATCH",api.DMZ,{"DestIP":"192.168.10.99","Enable":1})
 def test_nat_with_exact_readback(self):
  def http(method,path,payload=None):
   if method=="POST":self.data[api.NAT]=[{"Id":1,**payload,"Origin":"Static","Status":"Error"}]
   else:self.data[api.NAT]=[]
  rule={"protocol":"TCP","external_port":41023,"internal_client":"192.168.10.99","internal_port":41024,"description":"Mock rule"}
  with patch.object(api,"NAT_VERIFIED",True),patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=http) as called:
   self.assertTrue(self.c.change_port_forward("add",rule))
   stored=self.c._parse_forwarding(self.data[api.NAT])[0]
   self.assertTrue(self.c.change_port_forward("delete",stored))
   self.assertEqual(called.call_args_list[-1].args,("DELETE",api.NAT+"1"))
 def test_maintenance_guard_and_reset_pause(self):
  with patch.dict(api.MAINTENANCE,{"system_reset":("POST",api.BASE+"/command/reset")}),patch.object(self.c,"_login"),patch.object(self.c,"close") as close,patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_http",return_value=None) as called:
   with self.assertRaises(api.FormUnavailable):self.c.system_action("system_reset",False)
   called.assert_not_called()
   self.assertEqual(self.c.system_action("system_reset",True),"accepted")
   self.assertTrue(self.c._reset_pending);close.assert_not_called()

 def test_dmz_disable_retains_verified_destination(self):
  self.data[api.DMZ]={"Enable":1,"DestIP":"192.168.10.99"}
  def http(method,path,payload):self.data[path].update(payload)
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=http) as called:
   self.assertTrue(self.c.change_dmz({"enabled":False,"destination":""},True))
   called.assert_called_once_with("PATCH",api.DMZ,{"DestIP":"192.168.10.99","Enable":0})

 def test_steering_enable_and_disable_exact(self):
  def http(method,path,payload):self.data[path].update(payload)
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=http) as called:
   self.assertTrue(self.c.change_wifi(0,"steering",True))
   self.assertEqual(called.call_args.args,("PATCH",api.STEER,{"Enabled":1,"Encryption":"WPA2-WPA3-Personal"}))
   self.assertTrue(self.c.change_wifi(0,"steering",False))
   self.assertEqual(called.call_args.args,("PATCH",api.STEER,{"Enabled":0}))
 def test_steering_no_ack_readback_no_retry(self):
  # Simulate accepted PATCH followed by a frozen or unchanged readback.
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",return_value=None) as called,patch.object(api.time,"sleep"):
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"steering",True)
   called.assert_called_once()

 def test_active_steering_independent_fields_and_alias(self):
  self.data[api.STEER]={"Enabled":1,"SSID":"SharedMock","Password":"SampleWifi123","Encryption":"WPA2-WPA3-Personal","Encryption_options":{"WPA2-WPA3-Personal":1,"WPA3-Personal":1}}
  for p in api.MAIN:
   self.data[p]["ModeEnabled"]="WPA2-WPA3-Personal";self.data[p]["ModesAvailable"]={"WPA2-WPA3-Personal":1,"WPA3-Personal":1}
  for p in api.GUEST:self.data[p]={"SSID":"Guest","Password":"SyntheticGuest123","ModeEnabled":"WPA2-WPA3-Personal","Enable":0}
  def http(method,path,payload):
   self.data[path].update(payload)
   if path==api.MAIN[1]:
    if "SSID" in payload:self.data[api.STEER]["SSID"]=payload["SSID"]
    if "ModeEnabled" in payload:self.data[api.STEER]["Encryption"]=payload["ModeEnabled"]
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=http) as called:
   for i in (0,1):
    self.assertTrue(self.c.change_wifi(i,"ssid","MockIndependent"+str(i)))
    self.assertEqual(called.call_args.args,("PATCH",api.MAIN[i],{"SSID":"MockIndependent"+str(i)}))
    self.assertTrue(self.c.change_wifi(i,"security","WPA3-Personal"))
    self.assertEqual(called.call_args.args,("PATCH",api.MAIN[i],{"ModeEnabled":"WPA3-Personal"}))
    self.assertTrue(self.c.change_wifi(i,"security","WPA2-WPA3-Personal"))
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(i,"password","NoActiveChange")
   self.assertEqual(called.call_count,6)
   self.assertEqual(self.data[api.STEER]["SSID"],"MockIndependent1")
   self.assertEqual(self.data[api.STEER]["Enabled"],1)
 def test_experimental_radio_and_maintenance(self):
  def http(method,path,payload):self.data[path].update(payload)
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_get",side_effect=lambda p:self.data[p]),patch.object(self.c,"_http",side_effect=http) as called:
   self.assertTrue(self.c.change_wifi(0,"radio",False))
   called.assert_called_once_with("PATCH",api.MAIN[0],{"Enable":0})
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=(self.common,self.dash)),patch.object(self.c,"_http",return_value=None) as called:
   self.assertEqual(self.c.system_action("system_reboot",True),"accepted")
   called.assert_called_once_with("POST",api.BASE+"/command/reboot",{})

class TestGuest(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64,expected_id="serialtest")
  self.dash={"Wan":{"isBridge":False},"Wifi":{"BandSteeringEnabled":1,"Bands":[{"Band":"2.4"},{"Band":"5"}]}}
  self.guests={p:{"SSID":"Guest"+str(i),"Password":"SyntheticKey123","Enable":0,"IsolationEnable":1,"MainWifiEnabled":1,"ModeEnabled":"WPA2-WPA3-Personal","ModesAvailable":{"WPA2-Personal":1,"WPA3-Personal":1,"WPA2-WPA3-Personal":1,"None":1,"OWE":1,"WPA3-Personal-Compatibility":1}} for i,p in enumerate(api.GUEST)}
 def get(self,p):return self.guests[p]
 def write(self,method,path,body):
  self.assertEqual(method,"PATCH");self.assertIn(path,api.GUEST)
  self.assertTrue(self.c._valid_write(method,path,body));self.guests[path].update(body)
 def test_steering_independent_no_keys(self):
  out=self.c._guest_state(self.dash["Wan"],self.dash["Wifi"],list(self.guests.values()))
  self.assertTrue(out["wifi_24_guest_profile_writable"])
  self.assertTrue(out["wifi_5_guest_radio_writable"])
  self.assertEqual(out["wifi_5_guest_security_options"],list(api.GUEST_MODES))
  self.assertNotIn("SyntheticKey123",repr(out))
 def test_all_controls(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=({},self.dash)),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_http",side_effect=self.write) as calls:
   for i in range(2):
    self.assertTrue(self.c.change_wifi(i,"guest_ssid","NewGuest"+str(i)))
    self.assertEqual(calls.call_args.args[1],api.GUEST[i])
    self.assertEqual(calls.call_args.args[2],{"SSID":"NewGuest"+str(i),"Password":"SyntheticKey123","ModeEnabled":"WPA2-WPA3-Personal","Enable":0})
    self.assertTrue(self.c.change_wifi(i,"guest_password","SyntheticChanged123"))
    self.assertTrue(self.c.change_wifi(i,"guest_security","WPA3-Personal"))
    self.assertTrue(self.c.change_wifi(i,"guest_radio",True))
    self.assertTrue(self.c.change_wifi(i,"guest_radio",False))
    self.assertEqual(self.guests[api.GUEST[i]]["IsolationEnable"],1)
   self.assertEqual(calls.call_count,10)
 def test_identity_isolation_router_band_main_guards(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=({},self.dash)),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_http") as calls:
   for k,v in (("MainWifiEnabled",0),("IsolationEnable",0),("Band","5")):
    g=self.guests[api.GUEST[0]];old=g.get(k);g[k]=v
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"guest_radio",True)
    if old is None:g.pop(k)
    else:g[k]=old
   self.dash["Wan"]["isBridge"]=True
   with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"guest_password","SyntheticChanged123")
   calls.assert_not_called()
 def test_readback_uncertain_no_repeat(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identify",return_value=({},self.dash)),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_http",return_value=None) as calls,patch.object(api.time,"sleep"):
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(1,"guest_radio",True)
   calls.assert_called_once_with("PATCH",api.GUEST[1],{"Enable":1})
 def test_strict_payload(self):
  self.assertFalse(self.c._valid_write("PATCH",api.GUEST[0],{"IsolationEnable":0}))
  self.assertFalse(self.c._valid_write("PATCH",api.GUEST[0],{"SSID":"Guest","Password":"SyntheticKey123","ModeEnabled":"None","Enable":1}))
  self.assertFalse(self.c._valid_write("PATCH",api.GUEST[0],{"Enable":1,"MainWifiEnabled":1}))
  self.assertFalse(self.c._valid_write("PATCH",api.GUEST[0]+"/",{"Enable":1}))


class NativeClients(unittest.TestCase):
 def test_active_lan_and_inactive_wifi(self):
  raw=[{"active":1,"hostName":"Example-PC","macAddress":"02:00:00:00:00:01","interfaceType":"LAN","ipAddress":["192.0.2.10","2001:db8::1","fe80::1"],"remainingLease":86279,"type":"Client","parentID":"DONTDUMP"},{"active":0,"hostName":"Example-WiFi","macAddress":"02:00:00:00:00:02","interfaceType":"Wi-Fi","ipAddress":["192.0.2.11"],"remainingLease":85400,"type":"Client","signalStrength":0}]
  a,b=api.parse_clients(raw)
  self.assertIs(a["online"],True);self.assertIs(b["online"],False)
  self.assertEqual(a["ipv4"],"192.0.2.10");self.assertEqual(a["ipv6"],"2001:db8::1");self.assertEqual(a["ipv6_link_local"],"fe80::1")
  self.assertEqual(b["interface"],"Wi-Fi");self.assertEqual(b["expires_seconds"],85400)
  self.assertIsNone(a["connected_seconds"])
  self.assertNotIn("DONTDUMP",str(a));self.assertNotIn("signalStrength",b)
  self.assertEqual(api.parse_clients([]),[])
  with self.assertRaises(ValueError):api.parse_clients([raw[0],raw[0]])
  with self.assertRaises(ValueError):api.parse_clients({"error":"invalid"})
