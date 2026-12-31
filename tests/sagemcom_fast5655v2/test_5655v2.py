import importlib,sys,types,pathlib,unittest,json
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"sagemcom_fast5655v2"
pkg=types.ModuleType("sagemcom_fast5655v2");pkg.__path__=[str(ROOT)];sys.modules[pkg.__name__]=pkg
api=importlib.import_module("sagemcom_fast5655v2.api")
class Tests(unittest.TestCase):
 def setUp(self):
  self.c=api.Sagem5655v2Client("192.168.1.1","admin","syntheticPassword","a"*64,expected_id="testserial")
  self.addCleanup(patch.stopall)
  patch.object(self.c,"_router_mode",return_value=True).start()
  patch.object(api,"VERIFIED_WRITES",frozenset({"radio","ssid","password","security","steering","guest_radio","guest_ssid","guest_password","nat","dmz"})).start()
  patch.object(api,"MAINTENANCE",{"system_reboot":("reboot",{"source":"GUI"}),"system_reset":("reinitialize",{"RestoreMode":"FACTORY"})}).start()
 def test_identity_preflight(self):
  with patch.object(api,"_http",return_value=b"LoginController anon.login F@st 5655v2"):self.assertEqual(len(api.discover_identity("192.168.1.1")),64)
  with patch.object(api,"_http",return_value=b"unrelated"):
   with self.assertRaises(api.Sagem5655v2Error):api.discover_identity("192.168.1.1")
 def test_wrong_device_guard(self):
  data={api.INFO+"ModelName":"Fast5655v2AC",api.INFO+"ProductClass":"Fast5655",api.INFO+"SoftwareVersion":"SG3G10000636",api.INFO+"Manufacturer":"Sagemcom",api.INFO+"SerialNumber":"testSerial",api.INFO+"MACAddress":"12:34:56:78:90:ab"}
  with patch.object(self.c,"_get",return_value=data):self.assertEqual(self.c._check_model()["device_id"],"testserial")
  data[api.INFO+"SerialNumber"]="NotTheSame"
  with patch.object(self.c,"_get",return_value=data):
   with self.assertRaises(api.Sagem5655v2Error):self.c._check_model()
 def test_optical_offline_and_scaling(self):
  out={}
  api._parse_optical(out,[{"Alias":"OPTICAL0","Status":"DORMANT","OpticalSignalLevel":-2147483648,"TransmitOpticalLevel":-2147483648,"Temperature":20484,"Voltage":3338400,"Stats":{"BytesSent":"123","PacketsReceived":4}}])
  self.assertNotIn("rx_power",out);self.assertNotIn("tx_power",out)
  self.assertEqual(out["temperature"],20.484);self.assertEqual(out["voltage"],3.3384);self.assertEqual(out["optical_tx_bytes"],123)
 def test_wifi_paths_reference_and_filter(self):
  raw={api.MODE:"ROUTED",api.STEERING:False}
  for i in range(2):
   raw[api.RADIOS[i]+"Enable"]=True
   raw[api.SSIDS[i]+"SSID"]="Mock Network"
   raw[api.SSIDS[i]+"LowerLayers"]="Device/WiFi/Radios/Radio["+("RADIO2G4" if i==0 else "RADIO5G")+"]"
   raw[api.APS[i]+"SSIDReference"]="Device/WiFi/SSIDs/SSID["+("WL_PRIV" if i==0 else "WL_VIDEO_5G")+"]"
   raw[api.APS[i]+"Security/ModeEnabled"]="WPA2_PERSONAL"
   raw[api.APS[i]+"Security/ModesSupported"]="None,WPA-Personal,WPA2-Personal,WPA3-Personal,WPA2-WPA3-Personal"
  with patch.object(self.c,"_get",return_value=raw):
   state=self.c._wifi_state()
   self.assertTrue(state["wifi_24_profile_writable"]);self.assertTrue(state["wifi_5_radio_writable"])
   self.assertNotIn("NONE",state["wifi_24_security_options"])
   self.assertNotIn("KeyPassphrase",repr(state))
   raw[api.STEERING]=True
   self.assertTrue(self.c._wifi_state()["wifi_24_profile_writable"]);self.assertFalse(self.c._wifi_state()["wifi_24_password_writable"])
 def test_write_guard_and_no_retry(self):
  state={"wifi_24_radio_writable":True,"wifi_24_radio_enabled":True,"wifi_5_radio_enabled":True,"wifi_24_steering_enabled":True}
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_wifi_state",return_value=state),patch.object(self.c,"_set",side_effect=api.Sagem5655v2Error()) as setter:
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"radio",False)
   setter.assert_called_once_with(api.RADIOS[0]+"Enable",False)
 def test_reset_ack_and_stops_polls(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout") as logout,patch.object(self.c,"_check_model"),patch.object(self.c,"_exchange",return_value=[{"error":{"code":16777238,"description":"Applied"}}]) as call:
   with self.assertRaises(api.FormUnavailable):self.c.system_action("system_reset",False)
   call.assert_not_called()
   self.assertEqual(self.c.system_action("system_reset",True),"accepted")
   call.assert_called_once_with([api._action("reinitialize","Device",{"RestoreMode":"FACTORY"})])
   self.assertTrue(self.c._reset_pending);logout.assert_not_called()
 def test_rejected_login_raises_authentication_error(self):
  for outer,action in ((16777236,16777223),("16777236","16777223"),(16777216,16777223)):
   with self.subTest(outer=outer,action=action):
    response={"reply":{"error":{"code":outer},"actions":[{"error":{"code":action,"description":"XMO_AUTHENTICATION_ERR"}}]}}
    with patch.object(api,"discover_identity",return_value="a"*64),patch.object(api,"_http",return_value=json.dumps(response).encode()) as http:
     with self.assertRaises(api.AuthenticationError):self.c._login()
     http.assert_called_once()
     self.assertEqual(self.c._session,"0")
    with patch.object(api,"_http",return_value=json.dumps(response).encode()),patch.object(api.time,"sleep"):
     with self.assertRaises(api.AuthenticationError):self.c._exchange([api._action("getValue","Device/DeviceInfo/ModelName")],optional=True)
 def test_generic_outer_and_session_limit_remain_distinct(self):
  for code in (16777225,123):
   response={"reply":{"error":{"code":16777236},"actions":[{"error":{"code":code}}]}}
   with patch.object(api,"_http",return_value=json.dumps(response).encode()):
    with self.assertRaises(api.Sagem5655v2Error) as err:self.c._exchange([api._action("logIn")])
    self.assertNotIsInstance(err.exception,api.AuthenticationError)
 def test_auth_request(self):
  payloads=[]
  def http(host,method,path,body):
   from urllib.parse import parse_qs
   data=json.loads(parse_qs(body.decode())["req"][0])["request"];payloads.append(data)
   return json.dumps({"reply":{"error":{"code":16777216,"description":"Ok"},"actions":[{"error":{"code":16777238,"description":"Applied"},"callbacks":[{"parameters":{"id":"16","nonce":"xyz"}}]}]}}).encode()
  with patch.object(api,"discover_identity",return_value="a"*64),patch.object(api,"_http",side_effect=http),patch.object(api.time,"sleep"):
   self.c._login();self.c._exchange([api._action("getValue","Device/DeviceInfo/ModelName")])
  self.assertNotIn("jwt-auth",payloads[0]["actions"][0]["parameters"]["session-options"])
  self.assertEqual(payloads[1]["session-id"],"16")
  for i,nonce in enumerate(("","xyz")):
   q=payloads[i];ha1=api._sha("admin:"+nonce+":"+api._sha("syntheticPassword"))
   self.assertEqual(q["auth-key"],api._sha(ha1+":"+str(i)+":"+str(q["cnonce"])+":JSON:"+api.PATH))
if __name__=="__main__":unittest.main()

class TestGuest(unittest.TestCase):
 def setUp(self):
  self.c=api.Sagem5655v2Client("192.168.10.1","admin","syntheticPassword","a"*64,expected_id="testserial")
  self.addCleanup(patch.stopall)
  patch.object(self.c,"_router_mode",return_value=True).start()
  self.raw={api.MODE:"ROUTED",api.STEERING:True,api.RADIOS[0]+"Enable":True,api.RADIOS[1]+"Enable":True,api.IP_LAN+"IPv4Addresses":[{"IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}],api.IP_GUEST+"IPv4Addresses":[{"IPAddress":"192.168.150.1","SubnetMask":"255.255.255.0"}]}
  for i in range(2):
   s=api.GUEST_SSIDS[i];a=api.GUEST_APS[i]
   self.raw.update({s+"SSID":"Guest"+str(i),s+"Enable":False,a+"Enable":False,a+"IsolationEnable":True,a+"SSIDAdvertisementEnabled":True,s+"LowerLayers":"Device/WiFi/Radios/Radio["+("RADIO2G4" if i==0 else "RADIO5G")+"]",a+"SSIDReference":"Device/WiFi/SSIDs/SSID["+("WL_GUEST" if i==0 else "WL_GUEST_5G")+"]",a+"Security/ModeEnabled":"WPA2_PERSONAL",a+"Security/KeyPassphrase":"SyntheticKey123"})
   ss=api.SSIDS[i];aa=api.APS[i]
   self.raw.update({ss+"SSID":"Main"+str(i),ss+"Enable":True,ss+"LowerLayers":"Device/WiFi/Radios/Radio["+("RADIO2G4" if i==0 else "RADIO5G")+"]",aa+"Enable":True,aa+"IsolationEnable":False,aa+"SSIDAdvertisementEnabled":True,aa+"SSIDReference":"Device/WiFi/SSIDs/SSID["+("WL_PRIV" if i==0 else "WL_VIDEO_5G")+"]",aa+"Security/ModeEnabled":"WPA2_PERSONAL",aa+"Security/KeyPassphrase":"MockMainKey123"})

 def get(self,paths,*args):return {p:self.raw[p] for p in paths if p in self.raw}
 def set(self,p,v):self.raw[p]=v;return True
 def exchange(self,actions,*args,**kwargs):
  for row in actions:self.raw[row["xpath"]]=row["parameters"]["value"]
  return [{"id":row["id"],"error":{"code":16777238,"description":"Applied"}} for row in actions]
 def test_guest_state_no_secrets(self):
  data=self.c._guest_state(self.raw)
  self.assertTrue(data["wifi_24_guest_profile_writable"])
  self.assertTrue(data["wifi_24_guest_password_writable"])
  self.assertTrue(data["wifi_24_guest_radio_writable"])
  self.assertTrue(data["wifi_5_guest_profile_writable"])
  self.assertEqual(data["wifi_5_guest_security_options"],[])
  self.assertNotIn("SyntheticKey123",repr(data))
 def test_guest_only_disabled_2g_name_key(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_set",side_effect=self.set) as writes,patch.object(self.c,"_exchange",side_effect=self.exchange) as batch,patch.object(api.time,"sleep"):
   self.assertTrue(self.c.change_wifi(0,"guest_ssid","NewGuest24"))
   self.assertEqual(writes.call_args.args,(api.GUEST_SSIDS[0]+"SSID","NewGuest24"))
   self.assertTrue(self.c.change_wifi(0,"guest_password","SyntheticChanged123"))
   self.assertEqual(writes.call_args.args,(api.GUEST_APS[0]+"Security/KeyPassphrase","SyntheticChanged123"))
   for band,field,val in ((0,"guest_security","WPA3_PERSONAL"),):
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(band,field,val)
   batch.assert_not_called();self.assertEqual(writes.call_count,2)
 def test_both_guest_toggle_and_profile_preserve(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_set",side_effect=self.set) as writes,patch.object(self.c,"_exchange",side_effect=self.exchange) as batch,patch.object(api.time,"sleep"):
   for b in (0,1):
    before=dict(self.raw)
    self.assertTrue(self.c.change_wifi(b,"guest_radio",True))
    self.assertEqual(self.raw,{**before,api.GUEST_APS[b]+"Enable":True,api.GUEST_SSIDS[b]+"Enable":True})
    self.assertEqual(len(batch.call_args.args[0]),2)
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(b,"guest_ssid","New Guest")
    self.assertTrue(self.c.change_wifi(b,"guest_radio",False))
    self.assertEqual(self.raw,before)
    self.assertTrue(self.c.change_wifi(b,"guest_ssid","New Guest"))
    self.assertTrue(self.c.change_wifi(b,"guest_password","SyntheticChanged123"))
    self.assertEqual(self.raw,{**before,api.GUEST_SSIDS[b]+"SSID":"New Guest",api.GUEST_APS[b]+"Security/KeyPassphrase":"SyntheticChanged123"})
   self.assertEqual(batch.call_count,4)
   self.assertEqual(writes.call_count,4)
   self.raw[api.RADIOS[0]+"Enable"]=False
   with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"guest_radio",True)
   self.raw[api.RADIOS[0]+"Enable"]=True
   self.raw[api.GUEST_APS[1]+"Security/KeyPassphrase"]="********"
   with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"guest_radio",True)
   self.assertEqual(batch.call_count,4)
 def test_guest_toggle_partial_or_changed_other_fails_once(self):
  def bad(actions,*args,**kwargs):
   result=self.exchange(actions,*args,**kwargs)
   self.raw[api.GUEST_APS[1]+"IsolationEnable"]=False
   return result
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_exchange",side_effect=bad) as batch,patch.object(api.time,"sleep"):
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"guest_radio",True)
   self.assertEqual(batch.call_count,1)
 def test_guest_guard_and_readback_uncertain(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_set") as writes,patch.object(api.time,"sleep"):
   for k,v in ((api.MODE,"BRIDGED"),(api.GUEST_APS[0]+"SSIDReference","Device/WiFi/SSIDs/SSID[WL_PRIV]"),(api.GUEST_APS[0]+"IsolationEnable",False),(api.GUEST_APS[0]+"Enable",True),(api.GUEST_SSIDS[0]+"Enable",True)):
    old=self.raw[k];self.raw[k]=v
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"guest_password","SyntheticChanged123")
    self.raw[k]=old
   writes.assert_not_called()
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"guest_password","SyntheticChanged123")
   writes.assert_called_once()

class TestNat(unittest.TestCase):
 def setUp(self):
  self.c=api.Sagem5655v2Client("192.168.10.1","admin","mock","a"*64,expected_id="testserial")
  self.addCleanup(patch.stopall)
  patch.object(self.c,"_router_mode",return_value=True).start()
  patch.object(api,"VERIFIED_WRITES",frozenset({"nat","dmz"})).start()
  self.nat=importlib.import_module("sagemcom_fast5655v2.nat")
  self.dmz={"uid":1,"Alias":"API_DMZ","Service":"DMZ","Creator":"HIDDEN","Enable":False,"InternalClient":""}
  self.raw={api.MODE:"ROUTED",api.RADIOS[0]+"Enable":True,api.RADIOS[1]+"Enable":True,api.IP_LAN+"IPv4Addresses":[{"uid":1,"Alias":"IP_BR_LAN_ADDRESS","Status":"ENABLED","IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}],api.NAT:[self.dmz]}
  self.rule={"description":"mock","protocol":"TCP","external_port":41023,"internal_client":"192.168.10.99","internal_port":41024}
 def get(self,paths,*args):return {p:self.raw[p] for p in paths if p in self.raw}
 def exchange(self,actions,*args,**kwargs):
  self.assertEqual(len(actions),1);a=actions[0]
  if a["method"]=="addChild":
   self.assertEqual(a["xpath"],api.NAT)
   row=a["parameters"]["value"]["PortMapping"];self.assertIs(row["Enable"],False)
   self.raw[api.NAT].append({"uid":2,"Creator":"USER",**row})
  elif a["method"]=="deleteChild":
   self.assertEqual(a["xpath"],api.NAT+"/PortMapping[@uid=2]")
   self.assertNotIn("parameters",a)
   self.raw[api.NAT].pop()
  else:self.fail("Unexpected method")
  return [{"error":{"code":16777238,"description":"Applied"}}]
 def set(self,path,v):
  if path.startswith(api.DMZ):self.dmz[path.removeprefix(api.DMZ)]=v
  else:
   self.assertIn(path,(api.NAT+"/PortMapping[@uid=2]/Enable",api.NAT+"/PortMapping[@uid=2]/Description"))
   self.raw[api.NAT][1][path.rsplit("/",1)[1]]=v
  return True
 def test_add_and_delete_hidden_preserved(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_exchange",side_effect=self.exchange) as exchanges,patch.object(self.c,"_set",side_effect=self.set):
   for proto in ("TCP","UDP"):
    self.assertTrue(self.c.change_port_forward("add",{**self.rule,"protocol":proto}))
    rules,dmz=self.nat.parse_xmo(self.raw[api.NAT]);self.assertEqual(len(rules),1)
    self.assertEqual(rules[0]["id"],"2");self.assertTrue(rules[0]["enabled"]);self.assertEqual(rules[0]["protocol"],proto)
    self.assertTrue(self.c.change_port_forward("edit",{"rule":rules[0],"description":"Edited","enabled":False}))
    row=self.nat.parse_xmo(self.raw[api.NAT])[0][0];self.assertEqual(row["description"],"Edited");self.assertFalse(row["enabled"])
    self.assertTrue(self.c.change_port_forward("delete",row))
   self.assertEqual(self.raw[api.NAT],[self.dmz])
   self.assertEqual(exchanges.call_count,4)
 def test_dmz_enable_disable_and_guard(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_set",side_effect=self.set) as writes:
   with self.assertRaises(api.FormUnavailable):self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},False)
   with self.assertRaises(api.FormUnavailable):self.c.change_dmz({"enabled":True,"destination":"192.168.10.1"},True)
   writes.assert_not_called()
   self.assertTrue(self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},True))
   self.assertEqual(writes.call_args_list[0].args,(api.DMZ+"InternalClient","192.168.10.99"))
   self.assertTrue(self.dmz["Enable"])
   self.assertTrue(self.c.change_dmz({"enabled":False,"destination":""},True))
   self.assertEqual(self.dmz["InternalClient"],"");self.assertFalse(self.dmz["Enable"])
 def test_invalid_and_hidden_no_mutation(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_exchange") as exchanges:
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",{**self.rule,"protocol":"SCTP"})
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("delete",{"id":"1","origin":"Static"})
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",{**self.rule,"internal_client":"192.168.11.99"})
   exchanges.assert_not_called()
 def test_unknown_dmz_and_duplicate_uid_rejected(self):
  self.assertIsNone(self.nat.parse_xmo([self.dmz,{**self.dmz}]))
  self.assertIsNone(self.nat.parse_xmo([{**self.dmz,"Creator":"USER"}]))

class TestActualTopology(unittest.TestCase):
 def setUp(self):
  self.raw={api.MODE:None,api.BRIDGE_ENABLE:False,api.ROUTER_ENABLE:True,api.WAN_LOWER:api.PPP_DATA,api.PPP_ENABLE:True,
    api.BRIDGE_LOWER:api.VLAN_DATA,api.ROUTER_DEFAULT:True,api.ROUTER_STATUS:"ENABLED",api.WAN_ENABLE:True,api.PPP_LOWER:api.VLAN_DATA,api.DHCP_ENABLE:True,api.NAT_IF:[{"Interface":api.IP_DATA,"Enable":True,"SourceIP":"192.168.10.0/24"}],
    api.IP_LAN+"IPv4Addresses":[{"Alias":"IP_BR_LAN_ADDRESS","Status":"ENABLED","IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}]}
 def test_positive_without_mode_and_bridge_denied(self):
  self.assertTrue(api.verified_router_topology(self.raw))
  self.raw[api.MODE]="BRIDGED";self.assertFalse(api.verified_router_topology(self.raw))
  self.raw[api.MODE]=None;self.raw[api.BRIDGE_ENABLE]=True
  self.assertFalse(api.verified_router_topology(self.raw))
 def test_missing_any_required_denied(self):
  for key in tuple(self.raw):
   if key==api.MODE:continue
   old=self.raw.pop(key);self.assertFalse(api.verified_router_topology(self.raw));self.raw[key]=old
  self.raw[api.NAT_IF][0]["SourceIP"]="192.168.11.0/24";self.assertFalse(api.verified_router_topology(self.raw))
 def test_strict_numeric_acknowledgement(self):
  self.assertEqual(api._error({"error":{"code":16777216,"description":"Anything"}}),"XMO_REQUEST_NO_ERR")
  self.assertEqual(api._error({"error":{"code":16777238,"description":"Anything"}}),"XMO_NO_ERR")
  self.assertNotEqual(api._error({"error":{"description":"Applied"}}),"XMO_NO_ERR")
  self.assertEqual(api._error({"error":{"code":16777225}}),"SESSION_LIMIT")

class TestActualRadioWrites(unittest.TestCase):
 def test_both_bands_and_other_state_guard(self):
  c=api.Sagem5655v2Client("192.168.10.1","admin","SyntheticPass","a"*64,expected_id="testserial")
  actual={api.RADIOS[0]+"Enable":True,api.RADIOS[1]+"Enable":True,api.STEERING:True}
  def state():
   return {"wifi_24_radio_enabled":actual[api.RADIOS[0]+"Enable"],"wifi_5_radio_enabled":actual[api.RADIOS[1]+"Enable"],"wifi_24_steering_enabled":actual[api.STEERING],"wifi_24_radio_writable":True,"wifi_5_radio_writable":True}
  def get(paths,optional=True):return {p:actual.get(p) for p in paths}
  def set_value(p,v):actual[p]=v
  with patch.object(c,"_login"),patch.object(c,"_logout"),patch.object(c,"_check_model"),patch.object(c,"_wifi_state",side_effect=state),patch.object(c,"_get",side_effect=get),patch.object(c,"_set",side_effect=set_value) as setter,patch.object(api.time,"sleep"):
   for band in (0,1):
    for wanted in (False,True):
     self.assertTrue(c.change_wifi(band,"radio",wanted))
     self.assertEqual(setter.call_args.args,(api.RADIOS[band]+"Enable",wanted))
   self.assertEqual(setter.call_count,4)
   self.assertTrue(actual[api.STEERING])
   actual[api.STEERING]=None
   with self.assertRaises(api.FormUnavailable):c.change_wifi(0,"radio",False)
   self.assertEqual(setter.call_count,4)
   actual[api.STEERING]=True
   def bad(p,v):actual[p]=v;actual[api.STEERING]=False
   setter.side_effect=bad
   with self.assertRaises(api.MutationUncertain):c.change_wifi(0,"radio",False)
   self.assertEqual(setter.call_count,5)

class TestActualMainProfile(unittest.TestCase):
 def test_both_bands_and_steering(self):
  c=api.Sagem5655v2Client("192.168.10.1","admin","SyntheticPass","a"*64,expected_id="testserial")
  raw={api.MODE:"ROUTED",api.STEERING:True}
  for i in (0,1):
   raw.update({api.RADIOS[i]+"Enable":True,api.SSIDS[i]+"SSID":"Main"+str(i),api.SSIDS[i]+"LowerLayers":"Device/WiFi/Radios/Radio[ "+("RADIO2G4" if i==0 else "RADIO5G")+"]",api.APS[i]+"SSIDReference":"Device/WiFi/SSIDs/SSID["+("WL_PRIV" if i==0 else "WL_VIDEO_5G")+"]",api.APS[i]+"Security/ModeEnabled":"WPA2_PERSONAL",api.APS[i]+"Security/KeyPassphrase":"MockKey123456"})
   raw[api.SSIDS[i]+"LowerLayers"]=raw[api.SSIDS[i]+"LowerLayers"].replace("[ ","[")
  def get(paths,optional=True):return {p:raw[p] for p in paths if p in raw}
  def write(p,v):raw[p]=v
  with patch.object(c,"_login"),patch.object(c,"_logout"),patch.object(c,"_check_model"),patch.object(c,"_router_mode",return_value=True),patch.object(c,"_get",side_effect=get),patch.object(c,"_set",side_effect=write) as setter,patch.object(api.time,"sleep"):
   for i in (0,1):
    with self.assertRaises(api.FormUnavailable):c.change_wifi(i,"password","SyntheticUpdated123")
   setter.assert_not_called()
   self.assertTrue(c.change_wifi(0,"steering",False))
   self.assertEqual(setter.call_args.args,(api.STEERING,False))
   for i in (0,1):
    self.assertTrue(c.change_wifi(i,"ssid","Updated"+str(i)))
    self.assertEqual(setter.call_args.args,(api.SSIDS[i]+"SSID","Updated"+str(i)))
    self.assertTrue(c.change_wifi(i,"password","SyntheticUpdated123"))
    self.assertEqual(setter.call_args.args,(api.APS[i]+"Security/KeyPassphrase","SyntheticUpdated123"))
    with self.assertRaises(api.FormUnavailable):c.change_wifi(i,"security","WPA3_PERSONAL")
   self.assertEqual(setter.call_count,5)
   self.assertNotIn("SyntheticUpdated123",repr(c._wifi_state()))
   self.assertTrue(c.change_wifi(0,"steering",True))
   self.assertEqual(setter.call_count,6)

class TestActualActiveSteering(unittest.TestCase):
 def test_both_bands_independent_and_existing_keys(self):
  c=api.Sagem5655v2Client("192.168.10.1","admin","SyntheticPass","a"*64,expected_id="testserial")
  raw={api.MODE:"ROUTED",api.STEERING:True}
  for i in (0,1):
   raw.update({api.RADIOS[i]+"Enable":True,api.SSIDS[i]+"SSID":"Main"+str(i),api.SSIDS[i]+"LowerLayers":"Device/WiFi/Radios/Radio["+("RADIO2G4" if i==0 else "RADIO5G")+"]",api.APS[i]+"SSIDReference":"Device/WiFi/SSIDs/SSID["+("WL_PRIV" if i==0 else "WL_VIDEO_5G")+"]",api.APS[i]+"Security/ModeEnabled":"WPA2_PERSONAL",api.APS[i]+"Security/ModesSupported":"None,WPA2-Personal,WPA-WPA2-Personal,WEP-64",api.APS[i]+"Security/KeyPassphrase":"MockKey123456"+str(i)})
  def get(paths,optional=True):return {p:raw[p] for p in paths if p in raw}
  def write(p,v):raw[p]=v
  with patch.object(c,"_login"),patch.object(c,"_logout"),patch.object(c,"_check_model"),patch.object(c,"_router_mode",return_value=True),patch.object(c,"_get",side_effect=get),patch.object(c,"_set",side_effect=write) as setter,patch.object(api.time,"sleep"):
   original=dict(raw)
   for i in (0,1):
    before=dict(raw)
    self.assertTrue(c.change_wifi(i,"ssid","Updated"+str(i)))
    self.assertEqual(raw,{**before,api.SSIDS[i]+"SSID":"Updated"+str(i)})
    self.assertTrue(c.change_wifi(i,"security","WPA_WPA2_PERSONAL"))
    self.assertEqual(raw,{**before,api.SSIDS[i]+"SSID":"Updated"+str(i),api.APS[i]+"Security/ModeEnabled":"WPA_WPA2_PERSONAL"})
    self.assertTrue(c.change_wifi(i,"security","WPA2_PERSONAL"))
    self.assertTrue(c.change_wifi(i,"ssid",before[api.SSIDS[i]+"SSID"]))
    self.assertEqual(raw,before)
    with self.assertRaises(api.FormUnavailable):c.change_wifi(i,"password","SyntheticUpdated123")
    for mode in ("NONE","WEP_64","WPA3_PERSONAL"):
     with self.assertRaises(api.FormUnavailable):c.change_wifi(i,"security",mode)
   self.assertEqual(raw,original);self.assertEqual(setter.call_count,8)
   raw[api.APS[1]+"Security/KeyPassphrase"]="********"
   with self.assertRaises(api.FormUnavailable):c.change_wifi(0,"security","WPA_WPA2_PERSONAL")
   self.assertEqual(setter.call_count,8)
   raw.update(original)
   def bad(p,v):raw[p]=v;raw[api.APS[1]+"Security/KeyPassphrase"]="UnexpectedKey"
   setter.side_effect=bad
   with self.assertRaises(api.MutationUncertain):c.change_wifi(0,"security","WPA_WPA2_PERSONAL")
   self.assertEqual(setter.call_count,9)
