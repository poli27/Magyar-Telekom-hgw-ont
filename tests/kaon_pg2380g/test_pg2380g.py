import importlib,sys,types,pathlib,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"kaon_pg2380g"
pkg=types.ModuleType("kaon_pg2380g");pkg.__path__=[str(ROOT)];sys.modules[pkg.__name__]=pkg
api=importlib.import_module("kaon_pg2380g.api")
class Test(unittest.TestCase):
 def setUp(self):self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64,expected_id="serialtest")
 def test_login_logout(self):
  with patch.object(self.c,"_t12_request",return_value=(404,None)),patch.object(self.c,"_http",return_value={"token_type":"bearer","access_token":"syntheticToken","expires_in":300}) as h:
   self.c._login();self.assertEqual(self.c._token,"syntheticToken")
   self.c.close();self.assertIsNone(self.c._token)
   self.assertEqual(h.call_args_list[-1].args,("DELETE",api.AUTH,{}))
 def test_t12_login_identity_and_no_legacy_commands(self):
  nonce="ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
  calls=[]
  def req(method,path,body=None):
   calls.append((method,path,body))
   if path==api.T12_CHALLENGE:return 200,{"expires_in":60,"challenge":nonce}
   if path==api.T12_AUTH:return 200,{"expires_noaction":60,"expires_in":3600}
   if path==api.T12_DASH:return 200,{"RouterStatus":{"ModelName":"Kaon PG2380G","SoftwareVersion":"MT-MD6-t12","SerialNumber":"SerialTest","UpTime":42}}
   if path==api.AUTH:return 204,None
   raise AssertionError("Unexpected endpoint")
  with patch.object(self.c,"_t12_request",side_effect=req),patch.object(self.c,"_http") as legacy:
   out=self.c.poll()
   self.assertEqual(out["device_id"],"serialtest");self.assertEqual(out["firmware"],"MT-MD6-t12")
   self.assertIs(out["pg2380_t12"],True)
   self.assertEqual([x[:2] for x in calls],[("GET",api.T12_CHALLENGE),("POST",api.T12_AUTH),("GET",api.T12_DASH),("DELETE",api.AUTH)])
   self.assertEqual(calls[1][2],api.urlencode({"username":"admin","password":api.sha256((nonce+"MockPassphrase").encode()).hexdigest()}).encode())
   with self.assertRaises(api.FormUnavailable):self.c.system_action("system_reboot",True)
   legacy.assert_not_called()
  self.assertFalse(self.c._t12)
 def test_t12_rejected_login_not_retried(self):
  with patch.object(self.c,"_t12_request",side_effect=[(200,{"expires_in":60,"challenge":"ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"}),(401,None)]) as req,patch.object(self.c,"_http") as legacy:
   with self.assertRaises(api.AuthenticationError):self.c._login()
   self.assertEqual(req.call_count,2);legacy.assert_not_called()
 def test_exact_leaf_and_status(self):
  path=api.INFO+"ModelName"
  raw={path:{"requested_path":path,"status":200,"action":"Get","response":{"Device":{"DeviceInfo":{"ModelName":"Kaon PG2380G","SerialNumber":"mock"}}}}}
  with patch.object(self.c,"_http",return_value=raw):
   self.assertEqual(self.c._get([path]),{path:"Kaon PG2380G"})
   raw[path]["requested_path"]=api.INFO+"SerialNumber"
   self.assertEqual(self.c._get([path]),{})
 def test_wrong_device_guard(self):
  data={api.INFO+"ModelName":"Kaon PG2380G",api.INFO+"Manufacturer":"Kaon",api.INFO+"SerialNumber":"SerialTest"}
  with patch.object(self.c,"_get",return_value=data):self.assertEqual(self.c._identity()["device_id"],"serialtest")
  data[api.INFO+"SerialNumber"]="UnrelatedSerial"
  with patch.object(self.c,"_get",return_value=data):
   with self.assertRaises(api.KaonError):self.c._identity()
 def test_get_secret_not_regular_poll(self):
  with self.assertRaises(api.KaonError):self.c._get([api.KEYS[0]+"KeyPassphrase"])
  with self.assertRaises(api.KaonError):self.c._get(["Device."])
 def test_numeric_alias(self):
  raw={"Device":{"WiFi":{"Radio":{"1":{"Alias":"wifi0","Enable":1},"2":{"Alias":"wifi1","Enable":0}}}}}
  self.assertEqual(api._leaf(raw,"Device.WiFi.Radio.wifi1.Enable"),0)
  raw["Device"]["WiFi"]["Radio"]["2"]["Alias"]="unexpected"
  self.assertIsNone(api._leaf(raw,"Device.WiFi.Radio.wifi1.Enable"))
if __name__=="__main__":unittest.main()

class TestWrites(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64)
  self.raw={api.MODE:"vlanmode_ppp",api.STEERING:0}
  for i,band in enumerate(("2.4GHz","5GHz","6GHz")):
   self.raw[api.RADIOS[i]]={"Alias":"wifi"+str(i),"OperatingFrequencyBand":band,"Enable":1}
   self.raw[api.SSIDS[i]]={"Alias":"wlan"+str(i),"SSID":"MockNetwork"}
   self.raw[api.APS[i]+"Enable"]=1
   self.raw[api.APS[i]+"Security.ModeEnabled"]="WPA2-WPA3-Personal" if i<2 else "WPA3-Personal"
   self.raw[api.APS[i]+"Security.ModesAvailable"]="WPA2-Personal,WPA3-Personal,WPA2-WPA3-Personal" if i<2 else "WPA3-Personal"
   self.raw[api.KEYS[i]+"KeyPassphrase"]="SyntheticKey123"
   self.raw[api.KEYS[i]+"SAEPassphrase"]="" if i<2 else "SyntheticKey123"
 def test_three_bands_and_bridge(self):
  data=self.c._wifi_state(self.raw)
  self.assertTrue(data["wifi_6_radio_writable"])
  self.assertEqual(data["wifi_6_security_options"],["WPA3-Personal"])
  self.raw[api.STEERING]=1
  self.assertTrue(self.c._wifi_state(self.raw)["wifi_5_profile_writable"]);self.assertFalse(self.c._wifi_state(self.raw)["wifi_5_password_writable"])
  self.raw[api.STEERING]=0;self.raw[api.MODE]="unknown"
  self.assertFalse(self.c._wifi_state(self.raw)["wifi_24_profile_writable"])
 def test_active_steering_independent_name_mode(self):
  self.raw[api.STEERING]=1
  for i in range(3):
   self.raw[api.GUEST_SSIDS[i]]={"Alias":"wlan"+str(i)+"_1","SSID":"Guest"+str(i)}
   self.raw[api.GUEST_APS[i]+"Enable"]=0
   self.raw[api.GUEST_APS[i]+"Security.ModeEnabled"]="WPA3-Personal" if i==2 else "WPA2-WPA3-Personal"
   self.raw[api.GUEST_APS[i]+"DefaultDeviceType"]="Guest"
   self.raw[api.GUEST_APS[i]+"IsolationEnable"]=1
   self.raw[api.GUEST_APS[i]+"BridgeInterface"]="br-guest"
   self.raw[api.GUEST_KEYS[i]+"KeyPassphrase"]="SyntheticGuest123"
  def get(paths,**kw):return {p:self.raw[p] for p in paths if p in self.raw}
  def write(q,**kw):
   path,params=next(iter(q.items()))
   if path in api.SSIDS:self.raw[path]["SSID"]=params["SSID"]
   else:
    band=api.APS.index(path.removesuffix("Security."))
    for name,value in params.items():
     if name in ("KeyPassphrase","SAEPassphrase"):self.raw[api.KEYS[band]+name]=value
     else:self.raw[path+name]=value
   return True
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_fresh_wifi",return_value=self.raw),patch.object(self.c,"_get",side_effect=get),patch.object(self.c,"_batch",side_effect=write) as writes,patch.object(api.time,"sleep"):
   for i in range(3):
    self.assertTrue(self.c.change_wifi(i,"ssid","Updated"+str(i)))
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(i,"password","NoActiveChange123")
   for i in (0,1):
    self.assertTrue(self.c.change_wifi(i,"security","WPA3-Personal"))
    self.assertEqual(self.raw[api.KEYS[i]+"SAEPassphrase"],"SyntheticKey123")
    self.assertTrue(self.c.change_wifi(i,"security","WPA2-WPA3-Personal"))
    self.assertEqual(self.raw[api.KEYS[i]+"SAEPassphrase"],"")
   self.assertEqual(writes.call_count,7)
   self.assertEqual(self.raw[api.STEERING],1)
 def test_set_exact_response(self):
  path=api.APS[2];body={"Enable":0};reply={path:{"action":"Set","status":204,"requested_path":path}}
  with patch.object(self.c,"_http",return_value=reply) as h:
   self.assertTrue(self.c._batch({path:body},write=True))
   self.assertEqual(h.call_args.args[2],{path:{"action":"Set","path":path,"parameters":body}})
   reply[path]["requested_path"]=api.APS[1]
   with self.assertRaises(api.MutationUncertain):self.c._batch({path:body},write=True)
 def test_change_password_and_verify(self):
  def get(paths,**kw):return {p:self.raw[p] for p in paths if p in self.raw}
  def write(q,**kw):
   path,params=next(iter(q.items()))
   for name,value in params.items():
    if name in ("KeyPassphrase","SAEPassphrase"):self.raw[api.KEYS[2]+name]=value
    else:self.raw[path+name]=value
   return True
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_fresh_wifi",return_value=self.raw),patch.object(self.c,"_get",side_effect=get),patch.object(self.c,"_batch",side_effect=write) as writes,patch.object(api.time,"sleep"):
   self.assertTrue(self.c.change_wifi(2,"password","SyntheticNew123"))
   writes.assert_called_once_with({api.APS[2]+"Security.":{"SAEPassphrase":"SyntheticNew123"}},write=True)
 def test_mixed_uses_existing_key_when_sae_empty(self):
  def get(paths,**kw):return {p:self.raw[p] for p in paths if p in self.raw}
  with patch.object(self.c,"_get",side_effect=get):
   self.assertEqual(self.c._current_key(0,"WPA2-WPA3-Personal"),"SyntheticKey123")
   self.raw[api.KEYS[0]+"SAEPassphrase"]="DifferentKey123"
   self.assertIsNone(self.c._current_key(0,"WPA2-WPA3-Personal"))
 def test_uncertain_write_not_replayed(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_fresh_wifi",return_value=self.raw),patch.object(self.c,"_batch",side_effect=api.KaonError()) as writes:
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"ssid","MockNew")
   writes.assert_called_once()

class TestNat(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64)
  self.nat=importlib.import_module("kaon_pg2380g.nat")
  self.rule={"description":"Synthetic test","protocol":"TCP","internal_client":"192.168.10.99","external_port":41023,"internal_port":41024}
  self.raw={api.MODE:"vlanmode_ppp",api.LANIP:"192.168.10.1",api.LANMASK:"255.255.255.0",api.NAT:{}}
 def test_empty_mapping_get(self):
  raw={api.NAT:{"requested_path":api.NAT,"status":200,"action":"Get","response":{}}}
  with patch.object(self.c,"_http",return_value=raw):self.assertEqual(self.c._get([api.NAT]),{api.NAT:{}})
 def test_validate_lan(self):
  self.assertEqual(self.nat.valid_rule(self.rule,"192.168.10.1","255.255.255.0"),self.rule)
  for dest in ("192.168.11.99","192.168.10.1","192.168.10.255","192.168.10.0","8.8.8.8"):
   with self.assertRaises(self.nat.NatError):self.nat.valid_rule({**self.rule,"internal_client":dest},"192.168.10.1","255.255.255.0")
 def test_add_delete_readback(self):
  def get(paths,**kw):return {p:self.raw[p] for p in paths if p in self.raw}
  def http(method,path,body=None):
   if method=="DELETE":
    self.assertEqual(path,api.DELETE_PREFIX+"1.");self.raw[api.NAT]={};return True
   params=body[api.NAT]["parameters"]
   self.assertEqual(params["ExternalPort"],"41023")
   self.raw[api.NAT]={"1":{**params,"Origin":"Static","ExternalPortEndRange":0,"Status":"Error","Alias":"cpe-PortMapping-1"}}
   return {api.NAT:{"action":"Add","status":201,"requested_path":api.NAT,"response":{"path":api.NAT+"1.","uniqueKeys":{"Alias":"cpe-PortMapping-1"}}}}
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_get",side_effect=get),patch.object(self.c,"_http",side_effect=http) as called:
   self.assertTrue(self.c.change_port_forward("add",self.rule))
   existing=self.nat.parse_mappings(self.raw[api.NAT])[0]
   self.assertEqual(existing["status"],"Error") # Configuration saved, reachability not established.
   self.assertTrue(self.c.change_port_forward("delete",existing))
   self.assertEqual(len(called.call_args_list),2)
 def test_overlap_no_http(self):
  self.raw[api.NAT]={"1":{"ExternalPort":41000,"ExternalPortEndRange":42000,"Protocol":"TCP","Origin":"Static"}}
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_get",return_value=self.raw),patch.object(self.c,"_http") as called:
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",self.rule)
   called.assert_not_called()
 def test_wrong_rule_delete_no_http(self):
  self.raw[api.NAT]={"1":{"ExternalPort":41023,"Protocol":"TCP","Description":"Changed","Origin":"Static"}}
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_get",return_value=self.raw),patch.object(self.c,"_http") as called:
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("delete",{"id":"1","description":"Earlier","origin":"Static"})
   called.assert_not_called()
 def test_factory_ack_pause_no_logout(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close") as close,patch.object(self.c,"_identity"),patch.object(self.c,"_http",return_value=[{"outputArgs":{"FactoryReset":""},"executed":"Device.FactoryReset()"}]) as call:
   with self.assertRaises(api.FormUnavailable):self.c.system_action("system_reset",False)
   call.assert_not_called()
   self.assertEqual(self.c.system_action("system_reset",True),"accepted")
   self.assertTrue(self.c._reset_pending);close.assert_not_called()
   call.assert_called_once_with("POST",api.COMMANDS,{"command":"Device.FactoryReset()","commandKey":"","sendresp":True})

class TestDMZ(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64)
  self.nat=importlib.import_module("kaon_pg2380g.nat")
  self.raw={api.MODE:"vlanmode_ppp",api.LANIP:"192.168.10.1",api.LANMASK:"255.255.255.0",api.DMZ_DEST:"",api.DMZ_ENABLE:0}
 def test_dmz_validation(self):
  self.assertEqual(self.nat.valid_dmz({"enabled":False,"destination":""},"192.168.10.1","255.255.255.0"),{"enabled":False,"destination":""})
  for dest in ("","192.168.10.1","192.168.10.0","192.168.10.255","192.168.11.9","8.8.8.8"):
   with self.assertRaises(self.nat.NatError):self.nat.valid_dmz({"enabled":True,"destination":dest},"192.168.10.1","255.255.255.0")
  self.assertEqual(self.nat.valid_dmz({"enabled":True,"destination":"192.168.10.99"},"192.168.10.1","255.255.255.0")["destination"],"192.168.10.99")
 def test_dmz_confirmed_enable_and_clear(self):
  def get(paths,**kw):return {p:self.raw[p] for p in paths if p in self.raw}
  def write(q,**kw):
   self.raw[api.DMZ_DEST]=q[api.DMZ]["DestIP"];self.raw[api.DMZ_ENABLE]=q[api.DMZ]["Enable"];return True
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_get",side_effect=get),patch.object(self.c,"_batch",side_effect=write) as writes:
   with self.assertRaises(api.FormUnavailable):self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},False)
   writes.assert_not_called()
   self.assertTrue(self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},True))
   self.assertEqual(writes.call_args.args[0],{api.DMZ:{"Enable":1,"DestIP":"192.168.10.99"}})
   self.assertTrue(self.c.change_dmz({"enabled":False,"destination":""},True))
   self.assertEqual(writes.call_args.args[0],{api.DMZ:{"Enable":0,"DestIP":""}})
 def test_dmz_unverified_mode_or_readback(self):
  self.raw[api.MODE]="unknown"
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_get",return_value=self.raw),patch.object(self.c,"_batch") as writes:
   with self.assertRaises(api.FormUnavailable):self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},True)
   writes.assert_not_called()
   self.raw[api.MODE]="vlanmode_ppp"
   with self.assertRaises(api.MutationUncertain):self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},True)
   writes.assert_called_once()

class TestGuest(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","MockPassphrase","a"*64,expected_id="serialtest")
  self.raw={api.MODE:"vlanmode_ppp",api.STEERING:1}
  for i in range(3):
   ap=api.GUEST_APS[i];ssid=api.GUEST_SSIDS[i];key=api.GUEST_KEYS[i]
   self.raw.update({ap+"Enable":0,ap+"DefaultDeviceType":"Guest",ap+"IsolationEnable":1,ap+"BridgeInterface":"br-guest",ap+"Security.ModeEnabled":"WPA3-Personal",ap+"Security.ModesAvailable":"WPA2-Personal,WPA3-Personal,WPA2-WPA3-Personal",ssid+"SSID":"SyntheticGuest"+str(i),key+"KeyPassphrase":"SyntheticKey123"})
 def get(self,paths,**kw):return {p:self.raw[p] for p in paths if p in self.raw}
 def write(self,q,**kw):
  path,params=next(iter(q.items()))
  self.assertIn(path,api.GUEST_APS+api.GUEST_SSIDS+tuple(p+"Security." for p in api.GUEST_APS))
  for k,v in params.items():
   if k=="KeyPassphrase":
    i=api.GUEST_APS.index(path.removesuffix("Security."));self.raw[api.GUEST_KEYS[i]+k]=v
   else:self.raw[path+k]=v
  return True
 def test_guest_alias_no_recursive_sibling(self):
  row={"KaonManager":{"X_MT_WiFiSecurity":{"3":{"KeyPassphrase":"MainKey1234"},"6":{"KeyPassphrase":"GuestKey1234"}}}}
  self.assertEqual(api._leaf(row,api.GUEST_KEYS[2]+"KeyPassphrase"),"GuestKey1234")
  row["KaonManager"]["X_MT_WiFiSecurity"].pop("6")
  self.assertIsNone(api._leaf(row,api.GUEST_KEYS[2]+"KeyPassphrase"))
  row={"Device":{"WiFi":{"AccessPoint":{"4":{"WPS":{"Enable":1},"Enable":0}}}}}
  self.assertEqual(api._leaf(row,api.GUEST_APS[0]+"Enable"),0)
 def test_steering_independent_and_no_key_in_state(self):
  state=self.c._wifi_state(self.raw)
  self.assertTrue(state["wifi_24_guest_profile_writable"])
  self.assertTrue(state["wifi_5_guest_radio_writable"])
  self.assertEqual(state["wifi_6_guest_security_options"],["WPA3-Personal"])
  self.assertNotIn("SyntheticKey123",repr(state))
  self.raw[api.GUEST_APS[0]+"BridgeInterface"]="br-lan"
  self.assertFalse(self.c._wifi_state(self.raw)["wifi_24_guest_radio_writable"])
 def test_all_three_controls_readback(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_batch",side_effect=self.write) as writes,patch.object(api.time,"sleep"):
   for i in range(3):
    self.assertTrue(self.c.change_wifi(i,"guest_radio",True));self.assertEqual(writes.call_args.args[0],{api.GUEST_APS[i]:{"Enable":1}})
    self.assertTrue(self.c.change_wifi(i,"guest_ssid","OtherGuest"+str(i)));self.assertEqual(writes.call_args.args[0],{api.GUEST_SSIDS[i]:{"SSID":"OtherGuest"+str(i)}})
    self.assertTrue(self.c.change_wifi(i,"guest_password","SyntheticChanged123"));self.assertEqual(writes.call_args.args[0],{api.GUEST_APS[i]+"Security.":{"KeyPassphrase":"SyntheticChanged123"}})
   self.assertTrue(self.c.change_wifi(0,"guest_security","WPA2-Personal"))
   self.assertEqual(writes.call_args.args[0],{api.GUEST_APS[0]+"Security.":{"ModeEnabled":"WPA2-Personal","KeyPassphrase":"SyntheticChanged123"}})
   with self.assertRaises(api.FormUnavailable):self.c.change_wifi(2,"guest_security","WPA2-Personal")
   self.assertEqual(writes.call_count,10)
 def test_guard_and_uncertain_no_retry(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"close"),patch.object(self.c,"_identity"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_batch",return_value=True) as writes,patch.object(api.time,"sleep"):
   for k,v in [(api.MODE,"unknown"),(api.GUEST_APS[0]+"DefaultDeviceType","Main"),(api.GUEST_APS[0]+"IsolationEnable",0),(api.GUEST_APS[0]+"BridgeInterface","br-lan")]:
    old=self.raw[k];self.raw[k]=v
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"guest_radio",True)
    self.raw[k]=old
   writes.assert_not_called()
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"guest_radio",True)
   writes.assert_called_once()
 def test_write_path_strict(self):
  self.assertTrue(api._valid_set(api.GUEST_APS[2]+"Security.",{"KeyPassphrase":"SyntheticKey123"}))
  self.assertFalse(api._valid_set(api.GUEST_APS[2]+"Security.",{"ModeEnabled":"WPA2-Personal","KeyPassphrase":"SyntheticKey123"}))
  self.assertFalse(api._valid_set(api.GUEST_APS[0],{"IsolationEnable":0}))
  self.assertFalse(api._valid_set(api.GUEST_APS[0]+"Security.",{"SAEPassphrase":"SyntheticKey123"}))
  with self.assertRaises(api.KaonError):self.c._get([api.GUEST_KEYS[0]+"KeyPassphrase"])


class NativeClients(unittest.TestCase):
 def test_verified_numeric_host_map(self):
  raw={"1":{"Active":1,"HostName":"Example-PC","PhysAddress":"02:00:00:00:00:01","InterfaceType":"Ethernet","IPAddress":"192.0.2.10","IPv4Address":{"1":{"IPAddress":"192.0.2.10"},"2":{"IPAddress":"192.0.2.11"}},"IPv6Address":{"1":{"IPAddress":"fe80::1"},"2":{"IPAddress":"2001:db8::1"}},"ActiveLastChange":"2026-01-02T03:04:05.123456789Z","WANStats":{"unused":"DONTDUMP"}},"2":{"Active":0,"PhysAddress":"02:00:00:00:00:02","HostName":"Example-Other","InterfaceType":"Other","IPAddress":"192.0.2.12"}}
  a,b=api.parse_clients(raw)
  self.assertIs(a["online"],True);self.assertIs(b["online"],False)
  self.assertEqual(a["ipv4"],"192.0.2.10, 192.0.2.11");self.assertEqual(a["ipv6"],"2001:db8::1");self.assertEqual(a["ipv6_link_local"],"fe80::1")
  self.assertEqual(a["activity_changed_at"],"2026-01-02T03:04:05.123456789Z")
  self.assertIsNone(a["connected_seconds"]);self.assertIsNone(a["expires_seconds"])
  self.assertNotIn("DONTDUMP",str(a));self.assertEqual(api.parse_clients({}),[])
  with self.assertRaises(ValueError):api.parse_clients({"1":raw["1"],"2":raw["1"]})
  with self.assertRaises(ValueError):api.parse_clients([])
