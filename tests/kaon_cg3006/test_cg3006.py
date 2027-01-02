import importlib,sys,types,pathlib,unittest,json
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"kaon_cg3006"
pkg=types.ModuleType("kaon_cg3006");pkg.__path__=[str(ROOT)];sys.modules[pkg.__name__]=pkg
api=importlib.import_module("kaon_cg3006.api")
transport=importlib.import_module("kaon_cg3006.transport")
class MockWS:
 def __init__(self,returned="syntheticSecret"):self.requests=[];self.closed=False;self.returned=returned
 def request(self,req):
  self.requests.append(req)
  if req["method"]=="CMD_AUTH":result=[{"id":1}]
  else:result=[{}, {}, {"PT_OWRT_UBUS_RESULT":json.dumps({"currentid":"admin","currentpassword":self.returned})}]
  return {"jsonrpc":"2.0","id":req["id"],"result":result}
 def close(self):self.closed=True
class Test(unittest.TestCase):
 def setUp(self):self.c=api.KaonClient("192.168.10.1","admin","syntheticSecret","a"*64)
 def test_auth_verify_and_no_secrets_in_data(self):
  w=MockWS()
  with patch.object(api,"WebSocket",return_value=w),patch.object(api,"discover_fingerprint",return_value="a"*64):
   self.c._login()
  self.assertTrue(self.c._authenticated)
  self.assertEqual(len(w.requests),2)
  self.assertEqual(w.requests[0]["params"]["MINK_CREDENTIALS"],"admin:"+api._hash("syntheticSecret"))
  self.assertEqual(w.requests[1]["params"]["PT_OWRT_UBUS_PATH"],"webdevice.webcredential")
  with self.assertRaises(api.KaonError):self.c._ubus("webdevice.webcredential","get")
  self.c.close();self.assertTrue(w.closed)
 def test_wrong_password_fails_and_no_other_data(self):
  w=MockWS("otherSecret")
  with patch.object(api,"WebSocket",return_value=w),patch.object(api,"discover_fingerprint",return_value="a"*64):
   with self.assertRaises(api.AuthenticationError):self.c._login()
  self.assertFalse(self.c._authenticated);self.assertEqual(len(w.requests),2);self.assertTrue(w.closed)
 def test_pre_auth_generic_call_rejected(self):
  with self.assertRaises(api.AuthenticationError):self.c._ubus("modem","get_info")
  with self.assertRaises(api.AuthenticationError):self.c._ubus("system","exec",auth_stage=True)
 def test_pin_mismatch_no_websocket(self):
  with patch.object(api,"WebSocket") as ws,patch.object(api,"discover_fingerprint",return_value="b"*64):
   with self.assertRaises(api.CertificateError):self.c._login()
   ws.assert_not_called()
 def test_public_network_refused(self):
  self.assertFalse(transport.private_ipv4("8.8.8.8"))
  with self.assertRaises(api.CertificateError):api.KaonClient("8.8.8.8","admin","password","a"*64)
if __name__=="__main__":unittest.main()

class TestParser(unittest.TestCase):
 def test_channels(self):
  p=importlib.import_module("kaon_cg3006.parser")
  d=p.parse_channels({"channels_data":[["1","0","SC-QAM downstream","Not bonded","Not locked","0","0","0 dB","0 dBmV","Other","0","0","0"],["2","3","SC-QAM downstream","Bonded","Locked","378000000","8000000","41 dB","3.5 dBmV","256QAM","100","5","0"]]})
  u=p.parse_channels({"channels_data":[["1","3","ATDMA","Bonded","Locked","24000000","6400000","44.5 dBmV","64QAM"]]},True)
  self.assertFalse(d[0]["locked"]);self.assertIsNone(d[0]["power_dbmv"]);self.assertEqual(d[1]["frequency_mhz"],378)
  self.assertEqual(d[1]["uncorrectable"],0);self.assertEqual(u[0]["power_dbmv"],44.5)
  out=p.summarize_channels(d,u);self.assertEqual(out["downstream_channels"],1);self.assertEqual(out["us_power_min"],44.5)
 def test_boot_identity_partial_guard(self):
  c=api.KaonClient("192.168.10.1","admin","syntheticSecret","a"*64)
  board={"model":"Kaonmedia CG3000T","board_name":"kaon,cg3000t","hostname":"CG3006-aabbcc"}
  cm={"class":"Unknown","mac":"","serial":""}
  def get(path,method,*a):return board if path=="system" else cm
  with patch.object(c,"_ubus",side_effect=get):
   self.assertFalse(c._identity()["identity_ready"])
   with self.assertRaises(api.FormUnavailable):c._identity(True)
   cm.update({"class":"CG3006","mac":"00:11:22:AA:BB:CC","serial":"SYNTHETIC123"})
   self.assertTrue(c._identity(True)["identity_ready"])
   cm["serial"]="MISMATCH"
   with self.assertRaises(api.KaonError):c._identity(True)
 def test_crypto(self):
  w=importlib.import_module("kaon_cg3006.wifi")
  a=w.encrypt_key("MockWifiKey123");b=w.encrypt_key("MockWifiKey123")
  self.assertNotEqual(a,b);self.assertEqual(w.decrypt_key(a),"MockWifiKey123")

class TestWrites(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","syntheticSecret","a"*64)
  self.key=api.encrypt_key("MockWifiKey123")
  self.ifaces={"values":{"default_radio0":{".type":"wifi-iface",".name":"default_radio0","device":"radio0","ifname":"wl0","ssid":"Mock24","encryption":"psk2","key":self.key},"default_radio1":{".type":"wifi-iface",".name":"default_radio1","device":"radio1","ifname":"wl1","ssid":"Mock5","encryption":"psk2","key":self.key}}}
  self.radios=[{"values":{"bandsteering":"0"}},{"values":{"bandsteering":"0"}}]
  self.bridge={"result":{"bridge":{"status":"off"}}}
 def test_radio_write_guard(self):
  p={"config":"wireless","type":"wifi-device","section":"radio0","values":{"disabled":"0"}}
  for patch_values in [{"section":"radio2"},{"values":{"disabled":"1"}},{"values":{"disabled":"0","other":"1"}}]:
   self.assertFalse(api._valid_write(("uci","set"),{**p,**patch_values}))
 def test_radio_restart_before_merge(self):
  for i,r in enumerate(self.radios):r["values"].update(disabled=str(i),band=("2g","5g")[i])
  calls=[]
  def ubus(path,method,args=None,**kwargs):
   calls.append(method)
   if method=="set":
    self.assertTrue(api._valid_write((path,method),args))
    self.assertEqual(args["section"],"radio1")
    self.radios[1]["values"]["disabled"]="0"
   if method=="bandsteering":
    for r in self.radios:r["values"]["bandsteering"]="1"
    self.ifaces["values"]["default_radio0"]["ssid"]="Mock5"
    return {"status":"ok","bandsteering":"1"}
   return {"status":"ok"}
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity",return_value={"cm_software_version":"1.01.41"}),patch.object(self.c,"_wireless",return_value=(self.ifaces,self.radios,self.bridge)),patch.object(self.c,"_ubus",side_effect=ubus),patch.object(api.time,"sleep"):
   self.assertTrue(self.c.change_wifi(0,"steering",True))
   self.assertEqual(calls,["set","commit","wifi","bandsteering","wifi"])
 def test_write_guard_bridge_and_steering(self):
  self.assertTrue(self.c._wifi_controls(self.ifaces,self.radios,self.bridge,True)["wifi_24_profile_writable"])
  self.assertFalse(self.c._wifi_controls(self.ifaces,self.radios,self.bridge,False)["wifi_24_profile_writable"])
  self.assertFalse(self.c._wifi_controls(self.ifaces,self.radios,{"result":{"bridge":{"status":"on"}}},True)["wifi_24_profile_writable"])
  self.assertFalse(self.c._wifi_controls(self.ifaces,self.radios,self.bridge,True)["wifi_24_radio_writable"])
  self.radios[0]["values"]["bandsteering"]="1";self.radios[1]["values"]["bandsteering"]="1"
  self.assertFalse(self.c._wifi_controls(self.ifaces,self.radios,self.bridge,True)["wifi_24_profile_writable"])
 def test_profile_save_preserves_current_key(self):
  writes=[]
  def ubus(path,method,args=None,**kwargs):
   if method=="set":
    self.ifaces["values"]["default_radio0"].update(args["values"]);writes.append((path,method,args))
   if method=="get":return {"values":self.ifaces["values"]["default_radio0"]}
   return {"status":"ok"}
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_wireless",return_value=(self.ifaces,self.radios,self.bridge)),patch.object(self.c,"_ubus",side_effect=ubus),patch.object(api.time,"sleep"):
   self.assertTrue(self.c.change_wifi(0,"security","sae"))
   self.assertEqual(len(writes),1)
   values=writes[0][2]["values"]
   self.assertEqual(values["encryption"],"sae");self.assertEqual(api.decrypt_key(values["key"]),"MockWifiKey123")
 def test_profile_failure_no_replay(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_wireless",return_value=(self.ifaces,self.radios,self.bridge)),patch.object(self.c,"_ubus",side_effect=api.KaonError()) as ubus:
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"ssid","MockNew")
   ubus.assert_called_once()
 def test_echo_check(self):
  self.c._authenticated=True
  args={"config":"wireless"}
  good=[{"PT_MINK_DTYPE":"sysagentd"},{"PT_MINK_DID":"ag01"},{"PT_OWRT_UBUS_PATH":"uci"},{"PT_OWRT_UBUS_METHOD":"commit"},{"PT_OWRT_UBUS_ARG":json.dumps(args)}]
  with patch.object(self.c,"_rpc",return_value=good):
   self.assertEqual(self.c._ubus("uci","commit",args,write=True),{"status":"ok"})
  with patch.object(self.c,"_rpc",return_value=good[:-1]):
   with self.assertRaises(api.MutationUncertain):self.c._ubus("uci","commit",args,write=True)

 def test_reboot_disconnect_is_uncertain(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_ubus",side_effect=api.KaonError()) as ubus:
   with self.assertRaises(api.FormUnavailable):self.c.system_action("system_reboot",False)
   ubus.assert_not_called()
   self.assertEqual(self.c.system_action("system_reboot",True),"uncertain")
   ubus.assert_called_once_with("webdevice.software","reboot",{},write=True)

 def test_factory_disconnect_pauses_and_no_replay(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_ubus",side_effect=api.KaonError()) as ubus:
   self.assertEqual(self.c.system_action("system_reset",True),"uncertain")
   self.assertTrue(self.c._reset_pending)
   ubus.assert_called_once_with("webdevice.software","factory",{},write=True)

class NativeClients(unittest.TestCase):
 def test_lease_only_list_and_fixed_ubus(self):
  raw={"result":{"leased_devices":[{"ip":"192.0.2.10","mac":"02:00:00:00:00:01","name":"Example-PC","unexpected":"DONTDUMP"}]}}
  a=api.parse_clients(raw)[0]
  self.assertEqual(a["ipv4"],"192.0.2.10");self.assertIsNone(a["online"]);self.assertIsNone(a["interface"]);self.assertIsNone(a["expires_seconds"])
  self.assertNotIn("DONTDUMP",str(a))
  self.assertEqual(api.parse_clients({"result":{"leased_devices":[]}}),[])
  self.assertIn(("webdevice.dhcp","get_devices"),api.READS)
  self.assertNotIn(("file","read"),api.READS)
  c=api.KaonClient("192.168.10.1","admin","syntheticSecret","a"*64)
  c._authenticated=True
  with self.assertRaises(api.KaonError):c._ubus("webdevice.dhcp","get_devices",{"unverified":1})
  with self.assertRaises(ValueError):api.parse_clients({"result":{}})
