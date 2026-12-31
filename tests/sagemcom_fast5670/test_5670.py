import importlib,sys,types,pathlib,unittest,json
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"sagemcom_fast5670"
pkg=types.ModuleType("sagemcom_fast5670");pkg.__path__=[str(ROOT)];sys.modules[pkg.__name__]=pkg
api=importlib.import_module("sagemcom_fast5670.api")
class Tests(unittest.TestCase):
 def setUp(self):self.c=api.Sagem5670Client("192.168.1.1","admin","syntheticPassword","a"*64,expected_id="testserial")
 def test_identity_preflight(self):
  with patch.object(api,"_http",return_value=b"LoginController anon.login"):self.assertEqual(len(api.discover_identity("192.168.1.1")),64)
  with patch.object(api,"_http",return_value=b"unrelated"):
   with self.assertRaises(api.Sagem5670Error):api.discover_identity("192.168.1.1")
 def test_wrong_device_guard(self):
  data={api.INFO+"ModelName":"Fast5670AX",api.INFO+"SoftwareVersion":"SGFm100254",api.INFO+"Manufacturer":"Sagemcom",api.INFO+"SerialNumber":"testSerial"}
  with patch.object(self.c,"_get",return_value=data):self.assertEqual(self.c._check_model()["device_id"],"testserial")
  data[api.INFO+"SerialNumber"]="NotTheSame"
  with patch.object(self.c,"_get",return_value=data):
   with self.assertRaises(api.Sagem5670Error):self.c._check_model()
 def test_optical_offline_and_scaling(self):
  out={}
  api._parse_optical(out,[{"Alias":"OPTICAL0","Status":"DORMANT","OpticalSignalLevel":-2147483648,"TransmitOpticalLevel":-2147483648,"Temperature":20484,"Voltage":3338400,"Stats":{"BytesSent":"123","PacketsReceived":4}}])
  self.assertNotIn("rx_power",out);self.assertNotIn("tx_power",out)
  self.assertEqual(out["temperature"],20.484);self.assertEqual(out["voltage"],3.3384);self.assertEqual(out["optical_tx_bytes"],123)
 def test_wifi_paths_reference_and_filter(self):
  raw={api.MODE:"GW",api.STEERING:False}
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
   self.assertFalse(self.c._wifi_state()["wifi_24_profile_writable"])
 def test_steering_remains_read_only_for_both_states(self):
  for enabled in (False,True):
   with patch.object(self.c,"_get",return_value={api.MODE:"GW",api.STEERING:enabled}):
    state=self.c._wifi_state()
    self.assertIs(state["wifi_24_steering_enabled"],enabled)
    self.assertIs(state["wifi_24_steering_writable"],False)
  with patch.object(self.c,"_login") as login,patch.object(self.c,"_set") as setter:
   for wanted in (True,False):
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"steering",wanted)
   login.assert_not_called();setter.assert_not_called()
 def test_write_guard_and_no_retry(self):
  state={"wifi_24_radio_writable":True,"wifi_24_radio_enabled":True}
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_wifi_state",return_value=state),patch.object(self.c,"_set",side_effect=api.Sagem5670Error()) as setter:
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(0,"radio",False)
   setter.assert_called_once_with(api.RADIOS[0]+"Enable",False)
 def test_security_transitions_preserve_active_key(self):
  base=api.APS[0]+"Security/";mode=base+"ModeEnabled";key=base+"KeyPassphrase";sae=base+"SAEPassphrase"
  raw={mode:"WPA2_PERSONAL",key:"dummyKey123",sae:""}
  state={"wifi_24_profile_writable":True,"wifi_24_security_value":"WPA2_PERSONAL","wifi_24_security_options":["WPA2_PERSONAL","WPA2_WPA3_PERSONAL","WPA3_PERSONAL"]}
  def get(paths,*_):return {p:raw[p] for p in paths if p in raw}
  def write(path,v):raw[path]=v
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_wifi_state",return_value=state),patch.object(self.c,"_get",side_effect=get),patch.object(self.c,"_set",side_effect=write),patch.object(api.time,"sleep"):
   self.assertTrue(self.c.change_wifi(0,"security","WPA2_WPA3_PERSONAL"))
   self.assertEqual(raw,{mode:"WPA2_WPA3_PERSONAL",key:"dummyKey123",sae:"dummyKey123"})
   state["wifi_24_security_value"]="WPA2_WPA3_PERSONAL"
   self.assertTrue(self.c.change_wifi(0,"password","newMockKey123"))
   self.assertEqual(raw[sae],raw[key]);self.assertEqual(raw[key],"newMockKey123")
   self.assertTrue(self.c.change_wifi(0,"security","WPA3_PERSONAL"))
   state["wifi_24_security_value"]="WPA3_PERSONAL"
   self.assertTrue(self.c.change_wifi(0,"password","newMockSae123"))
   self.assertEqual(raw[sae],"newMockSae123")
   self.assertTrue(self.c.change_wifi(0,"security","WPA2_PERSONAL"))
   self.assertEqual(raw[key],"newMockSae123")
   self.assertEqual(raw[mode],"WPA2_PERSONAL")
 def test_reset_ack_and_stops_polls(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout") as logout,patch.object(self.c,"_check_model"),patch.object(self.c,"_exchange",return_value=[{"error":{"description":"XMO_NO_ERR"}}]) as call:
   with self.assertRaises(api.FormUnavailable):self.c.system_action("system_reset",False)
   call.assert_not_called()
   self.assertEqual(self.c.system_action("system_reset",True),"accepted")
   call.assert_called_once_with([api._action("reinitialize","Device",{"RestoreMode":"FACTORY"})])
   self.assertTrue(self.c._reset_pending);logout.assert_not_called()
 def test_auth_request(self):
  payloads=[]
  def http(host,method,path,body):
   from urllib.parse import parse_qs
   data=json.loads(parse_qs(body.decode())["req"][0])["request"];payloads.append(data)
   return json.dumps({"reply":{"error":{"description":"XMO_REQUEST_NO_ERR"},"actions":[{"callbacks":[{"parameters":{"id":"16","nonce":"xyz"}}]}]}}).encode()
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
  self.c=api.Sagem5670Client("192.168.10.1","admin","syntheticPassword","a"*64,expected_id="testserial")
  self.raw={api.MODE:"GW",api.IP_LAN+"IPv4Addresses":[{"IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}],api.IP_GUEST+"IPv4Addresses":[{"IPAddress":"192.168.150.1","SubnetMask":"255.255.255.0"}]}
  for i in range(2):
   s=api.GUEST_SSIDS[i];a=api.GUEST_APS[i]
   self.raw.update({s+"SSID":"Guest"+str(i),s+"Enable":False,a+"Enable":False,s+"LowerLayers":"Device/WiFi/Radios/Radio["+("RADIO2G4" if i==0 else "RADIO5G")+"]",a+"SSIDReference":"Device/WiFi/SSIDs/SSID["+("WL_GUEST" if i==0 else "WL_GUEST_5G")+"]",a+"Security/ModeEnabled":"WPA2_PERSONAL",a+"Security/KeyPassphrase":"SyntheticKey123"})
 def get(self,paths,*args):return {p:self.raw[p] for p in paths if p in self.raw}
 def set(self,p,v):self.raw[p]=v;return True
 def exchange(self,actions,*args,**kwargs):
  for row in actions:self.raw[row["xpath"]]=row["parameters"]["value"]
  return [{"id":row["id"],"error":{"description":"XMO_NO_ERR"}} for row in actions]
 def test_guest_state_no_secrets(self):
  data=self.c._guest_state(self.raw)
  self.assertTrue(data["wifi_24_guest_profile_writable"])
  self.assertTrue(data["wifi_5_guest_radio_writable"])
  self.assertEqual(data["wifi_5_guest_security_options"],[])
  self.assertNotIn("SyntheticKey123",repr(data))
 def test_guest_controls_paired_readback(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_set",side_effect=self.set) as writes,patch.object(self.c,"_exchange",side_effect=self.exchange) as batch,patch.object(api.time,"sleep"):
   for i in range(2):
    self.assertTrue(self.c.change_wifi(i,"guest_ssid","NewGuest"+str(i)))
    self.assertEqual(writes.call_args.args,(api.GUEST_SSIDS[i]+"SSID","NewGuest"+str(i)))
    self.assertTrue(self.c.change_wifi(i,"guest_password","SyntheticChanged123"))
    self.assertEqual(writes.call_args.args,(api.GUEST_APS[i]+"Security/KeyPassphrase","SyntheticChanged123"))
    self.assertTrue(self.c.change_wifi(i,"guest_radio",True))
    self.assertEqual([a["xpath"] for a in batch.call_args.args[0]],[api.GUEST_APS[i]+"Enable",api.GUEST_SSIDS[i]+"Enable"])
    self.assertTrue(self.c.change_wifi(i,"guest_radio",False))
   self.assertEqual(batch.call_count,4)
   self.assertEqual(writes.call_count,4)
 def test_guest_guard_and_readback_uncertain(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_set") as writes,patch.object(api.time,"sleep"):
   for k,v in ((api.MODE,"BRIDGE"),(api.GUEST_APS[1]+"SSIDReference","Device/WiFi/SSIDs/SSID[WL_PRIV]"),(api.IP_GUEST+"IPv4Addresses",self.raw[api.IP_LAN+"IPv4Addresses"])):
    old=self.raw[k];self.raw[k]=v
    with self.assertRaises(api.FormUnavailable):self.c.change_wifi(1,"guest_password","SyntheticChanged123")
    self.raw[k]=old
   with self.assertRaises(api.FormUnavailable):self.c.change_wifi(1,"guest_security","WPA3_PERSONAL")
   writes.assert_not_called()
   with self.assertRaises(api.MutationUncertain):self.c.change_wifi(1,"guest_password","SyntheticChanged123")
   writes.assert_called_once()

class TestNat(unittest.TestCase):
 def setUp(self):
  self.c=api.Sagem5670Client("192.168.10.1","admin","mock","a"*64,expected_id="testserial")
  self.nat=importlib.import_module("sagemcom_fast5670.nat")
  self.dmz={"uid":1,"Alias":"API_DMZ","Service":"DMZ","Creator":"HIDDEN","Enable":False,"InternalClient":""}
  self.raw={api.MODE:"GW",api.IP_LAN+"IPv4Addresses":[{"uid":1,"Alias":"IP_BR_LAN_ADDRESS","Status":"ENABLED","IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}],api.NAT:[self.dmz]}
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
  return [{"error":{"description":"XMO_NO_ERR"}}]
 def set(self,path,v):
  if path.startswith(api.DMZ):self.dmz[path.removeprefix(api.DMZ)]=v
  else:
   self.assertEqual(path,api.NAT+"/PortMapping[@uid=2]/Enable")
   self.raw[api.NAT][1]["Enable"]=v
  return True
 def test_add_and_delete_hidden_preserved(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_exchange",side_effect=self.exchange) as exchanges,patch.object(self.c,"_set",side_effect=self.set):
   self.assertTrue(self.c.change_port_forward("add",self.rule))
   rules,dmz=self.nat.parse_xmo(self.raw[api.NAT]);self.assertEqual(len(rules),1)
   self.assertEqual(rules[0]["id"],"2");self.assertTrue(rules[0]["enabled"])
   self.assertTrue(self.c.change_port_forward("delete",rules[0]))
   self.assertEqual(self.raw[api.NAT],[self.dmz])
   self.assertEqual(exchanges.call_count,2)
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
 def test_invalid_and_udp_and_hidden_no_mutation(self):
  with patch.object(self.c,"_login"),patch.object(self.c,"_logout"),patch.object(self.c,"_check_model"),patch.object(self.c,"_get",side_effect=self.get),patch.object(self.c,"_exchange") as exchanges:
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",{**self.rule,"protocol":"UDP"})
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("delete",{"id":"1","origin":"Static"})
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",{**self.rule,"internal_client":"192.168.11.99"})
   exchanges.assert_not_called()
 def test_unknown_dmz_and_duplicate_uid_rejected(self):
  self.assertIsNone(self.nat.parse_xmo([self.dmz,{**self.dmz}]))
  self.assertIsNone(self.nat.parse_xmo([{**self.dmz,"Creator":"USER"}]))


class NativeClients(unittest.TestCase):
 def test_native_host_table_fields(self):
  row={"Active":True,"HostName":"Example-PC","PhysAddress":"02:00:00:00:00:01","IPAddress":"192.0.2.10","IPv4Addresses":[{"Active":True,"IPAddress":"192.0.2.10"}],"IPv6Addresses":[{"Active":True,"IPAddress":"2001:db8::1"},{"Active":True,"IPAddress":"fe80::1"},{"Active":False,"IPAddress":"2001:db8::2"}],"InterfaceType":"Ethernet","Layer1Interface":"Device/Ethernet/Interfaces/Interface[PHY4]","LeaseTimeRemaining":86269,"ActiveLastChange":"","Options":[{"OptionValue":"DONTDUMP"}]}
  a=api.parse_clients([row])[0]
  self.assertEqual(a["interface"],"Ethernet (PHY4)")
  self.assertEqual(a["ipv4"],"192.0.2.10");self.assertEqual(a["ipv6"],"2001:db8::1");self.assertEqual(a["ipv6_link_local"],"fe80::1")
  self.assertEqual(a["expires_seconds"],86269);self.assertIs(a["online"],True)
  self.assertIsNone(a["connected_seconds"]);self.assertNotIn("DONTDUMP",str(a))
  self.assertEqual(api.parse_clients([]),[])
  with self.assertRaises(ValueError):api.parse_clients([row,row])
  with self.assertRaises(ValueError):api.parse_clients(None)
