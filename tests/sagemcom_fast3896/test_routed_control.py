"""Offline verified router control regression tests; never contacts equipment."""
import sys,unittest,asyncio
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"sagemcom_fast3896"))
import routed_control as r
from nat_control import parse_xmo

class Client:
 def __init__(self):
  self.dmz={"uid":1,"Alias":"Sagemcom_API_DMZ","Service":"DMZ","Creator":"USER","Enable":False,"InternalClient":""}
  self.raw={r.INFO+"ModelName":"FAST3896_MAGYAR",r.INFO+"ModelNumber":"FAST3896",r.INFO+"SerialNumber":"TESTSERIAL",r.MODE:"GW",r.BRIDGE_PROFILE:"routed",r.LEGACY:False,r.MAC_FALLBACK:"12:34:56:78:90:ab",
      r.LAN:[{"uid":1,"Alias":"IP_BR_LAN_ADDRESS","Status":"ENABLED","IPAddress":"192.168.10.1","SubnetMask":"255.255.255.0"}],r.NAT:[self.dmz]}
  self.writes=[]
 async def _post(self,actions):
  out=[]
  for a in actions:
   method=a["method"];path=a["xpath"];params=a.get("parameters",{})
   ack={"id":a["id"],"error":{"description":"XMO_NO_ERR"}}
   if method=="getValue":
    import copy
    ack["callbacks"]=[{"parameters":{"value":copy.deepcopy(self.raw.get(path))}}]
   else:
    self.writes.append(a)
    if method=="addChild":
     assert path==r.NAT;row=params["value"]["PortMapping"];assert row["Enable"] is False
     self.raw[r.NAT].append({"uid":2,"Creator":"USER","Status":"DISABLED",**row})
    elif method=="deleteChild":
     assert path==r.NAT+"/PortMapping[@uid=2]" and "parameters" not in a;self.raw[r.NAT].pop()
    elif method=="setValue":
     if path.startswith(r.DMZ+"/"):self.dmz[path.rsplit("/",1)[1]]=params["value"]
     elif path.startswith(r.NAT+"/PortMapping[@uid=2]/"):self.raw[r.NAT][1][path.rsplit("/",1)[1]]=params["value"]
     else:self.raw[path]=params["value"]
    else:raise AssertionError(method)
   out.append(ack)
  return out

class Tests(unittest.TestCase):
 def setUp(self):
  self.c=Client()
  self.base={"confirmed":True,"serial":"testserial","cm_mac":"12:34:56:78:90:ab"}
  self.rule={"description":"mock","protocol":"TCP","external_port":41023,"internal_client":"192.168.10.99","internal_port":41024}
 def execute(self,action,data,**extra):return asyncio.run(r.execute(self.c,{**self.base,**extra,"action":action,"data":data}))
 def test_tcp_udp_create_edit_delete(self):
  for proto in ("TCP","UDP"):
   self.assertEqual(self.execute("nat_add",{**self.rule,"protocol":proto}),"applied")
   rules,dmz=parse_xmo(self.c.raw[r.NAT]);self.assertEqual(len(rules),1)
   row=rules[0];self.assertTrue(row["enabled"]);self.assertEqual(row["protocol"],proto)
   self.assertEqual(self.execute("nat_edit",{"rule":row,"description":"Edited","enabled":False}),"applied")
   row=parse_xmo(self.c.raw[r.NAT])[0][0];self.assertEqual(row["description"],"Edited");self.assertFalse(row["enabled"])
   self.assertEqual(self.execute("nat_delete",row),"applied")
   self.assertEqual(self.c.raw[r.NAT],[self.c.dmz])
 def test_dmz_confirmed_sequence(self):
  self.assertEqual(self.execute("dmz",{"destination":"192.168.10.99","enabled":True},confirmed=False),"unavailable")
  self.assertEqual(self.execute("dmz",{"destination":"192.168.10.1","enabled":True}),"unavailable")
  self.assertFalse(self.c.writes)
  self.assertEqual(self.execute("dmz",{"destination":"192.168.10.99","enabled":True}),"applied")
  self.assertEqual(self.c.writes[0]["xpath"],r.DMZ+"/InternalClient")
  self.assertTrue(self.c.dmz["Enable"])
  self.assertEqual(self.execute("dmz",{"destination":"","enabled":False}),"applied")
  self.assertFalse(self.c.dmz["Enable"]);self.assertEqual(self.c.dmz["InternalClient"],"")
 def test_identity_bridge_rule_guards(self):
  for extra in ({"serial":"wrong"},{"cm_mac":"12:34:56:78:90:ac"},{"confirmed":False}):
   self.assertEqual(self.execute("nat_add",self.rule,**extra),"unavailable")
  self.c.raw[r.BRIDGE_PROFILE]="bridged"
  with self.assertRaises(r.SagemcomError):self.execute("nat_add",self.rule)
  self.c.raw[r.BRIDGE_PROFILE]="routed";self.c.raw[r.LEGACY]=True
  with self.assertRaises(r.SagemcomError):self.execute("nat_add",self.rule)
  self.assertFalse(self.c.writes)
 def test_hidden_and_wrong_subnet(self):
  self.assertEqual(self.execute("nat_delete",{"id":"1","origin":"Static"}),"unavailable")
  self.assertEqual(self.execute("nat_add",{**self.rule,"internal_client":"192.168.11.99"}),"unavailable")
  self.assertFalse(self.c.writes)
 def test_uncertain_never_replay(self):
  orig=self.c._post
  async def post(actions):
   if actions[0]["method"]=="addChild":
    self.c.writes.append(actions[0]);raise r.SagemcomError("synthetic disconnect")
   return await orig(actions)
  self.c._post=post
  self.assertEqual(self.execute("nat_add",self.rule),"uncertain");self.assertEqual(len(self.c.writes),1)
 def test_snapshot_identity_no_secrets(self):
  snap=asyncio.run(r.read_snapshot(self.c))
  self.assertTrue(snap["port_forward_writable"]);self.assertTrue(snap["dmz_writable"])
  self.assertNotIn("Password",repr(snap))

class GuestTests(unittest.TestCase):
 def setUp(self):
  self.c=Client()
  self.base={"confirmed":True,"serial":"testserial","cm_mac":"12:34:56:78:90:ab"}
  for i in range(2):
   s=r.SSIDS[i];a=r.APS[i]
   self.c.raw.update({s+"SSID":"Guest"+str(i),s+"Enable":False,a+"Enable":True,s+"LowerLayers":"Device/WiFi/Radios/Radio["+("RADIO2G4" if i==0 else "RADIO5G")+"]",a+"SSIDReference":"Device/WiFi/SSIDs/SSID["+("WL_GUEST" if i==0 else "WL_GUEST_5G")+"]",a+"IsolationEnable":True,a+"Security/ModeEnabled":"WPA2_WPA3_PERSONAL",a+"Security/KeyPassphrase":"SyntheticKey123"})
 def execute(self,action,band,value):return asyncio.run(r.execute(self.c,{**self.base,"action":action,"data":{"band":band,"value":value}}))
 def test_guest_two_bands_restore_verified_off_state(self):
  for i in range(2):
   self.assertEqual(self.execute("guest_ssid",i,"New Guest "+str(i)),"applied")
   self.assertEqual(self.execute("guest_enable",i,True),"applied")
   self.assertTrue(self.c.raw[r.SSIDS[i]+"Enable"])
   self.assertEqual(self.execute("guest_enable",i,False),"applied")
   self.assertTrue(self.c.raw[r.APS[i]+"Enable"]);self.assertFalse(self.c.raw[r.SSIDS[i]+"Enable"])
   self.assertTrue(self.c.raw[r.APS[i]+"IsolationEnable"])
   self.assertEqual(self.c.raw[r.APS[i]+"Security/KeyPassphrase"],"SyntheticKey123")
  self.assertEqual(len(self.c.writes),10)
  snap=asyncio.run(r.read_snapshot(self.c))
  self.assertTrue(snap["guest_0"]["writable"])
  self.assertNotIn("SyntheticKey123",repr(snap))
 def test_guest_isolation_and_reference_guard(self):
  for p,v in ((r.APS[0]+"IsolationEnable",False),(r.APS[0]+"SSIDReference","Device/WiFi/SSIDs/SSID[WL_PRIV]"),(r.APS[0]+"Enable",False)):
   old=self.c.raw[p];self.c.raw[p]=v
   self.assertEqual(self.execute("guest_enable",0,True),"unavailable")
   self.c.raw[p]=old
  for action in ("guest_password","guest_security"):
   self.assertEqual(self.execute(action,0,"SyntheticKey123"),"unavailable")
  self.assertFalse(self.c.writes)
 def test_guest_mismatch_not_retry(self):
  orig=self.c._post
  async def post(actions):
   if actions[0]["method"]=="setValue":
    self.c.writes.extend(actions);return [{"id":a["id"],"error":{"description":"XMO_NO_ERR"}} for a in actions]
   return await orig(actions)
  self.c._post=post
  self.assertEqual(self.execute("guest_enable",0,True),"uncertain");self.assertEqual(len(self.c.writes),2)
