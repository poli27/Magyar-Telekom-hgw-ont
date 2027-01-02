"""Offline verified KAON schema, MD5 auth protocol, AES forms and reset guards."""
from pathlib import Path
import base64,copy,hashlib,importlib,sys,types,unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes

PKG=Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"kaon_cg3000"
pkg=types.ModuleType("kaon_cg3000");pkg.__path__=[str(PKG)];sys.modules[pkg.__name__]=pkg
api=importlib.import_module("kaon_cg3000.api")
parser=importlib.import_module("kaon_cg3000.parser")
wf=importlib.import_module("kaon_cg3000.wifi")
TOKEN="1234567890123456789"
CHALLENGE="synthetic-challenge"
def zero_cipher(value):
    v=value.encode("ascii")
    padded=v+b"\0"*((16-len(v)%16)%16)
    enc=Cipher(algorithms.AES(TOKEN[:16].encode("ascii")),modes.CBC(b"0000000000000000")).encryptor()
    return base64.b64encode(enc.update(padded)+enc.finalize()).decode("ascii")+"\n"

def wlan(band,ssid_id,ssid,key="ExampleWifi1"):
    val={"id":1 if band=="2g" else 0,"ssid_id":ssid_id,"status":ssid_id==0,
         "ssid":ssid,"bssid":"00:00:00:00:00:00","hidden":False,"isolate":False,
         "max-clients":"16","osen":"0","preauth":"0","reauth":"3600","rekey":"3600",
         "r-server-ip":"0.0.0.0","r-server-port":"1812","r-key":"","r-key-len":"0",
         "pmf":"0","enc-method":"PSK2" if ssid_id==0 else "none"}
    if ssid_id==0:val.update({"enc-key":zero_cipher(key),"enc-key-len":"16","enc-algorithm":"aes"})
    return val
def radio(band):
    common={"id":1 if band=="2g" else 0,"bandwidth":20,"channel":1,"txpwr":100,
            "wmm-adv":True,"wmf":True,"wmm":True,"airtime-frame":False,
            "nmode":"auto","phy":"n","currbw":"20","bwcap":"20"}
    common.update({"obss":True,"sideband":"-1"} if band=="2g" else {"dfs":False})
    return common
def fixture():
    return {"band-steering":True,"2g":{"radio":radio("2g"),"wlans":[wlan("2g",0,"Example"),wlan("2g",1,"Guest24")]},
            "5g":{"radio":radio("5g"),"wlans":[wlan("5g",0,"Example"),wlan("5g",1,"Guest5")]}}
OFFLINE={"index":1,"id":0,"lock-status":"Not Locked","channel-type":"SC-QAM Downstream",
         "bonding-status":"Partial Service","frequency":"0 Hz","width":"0 Hz","snr":"0.0 dB","receive-level":"-51.3 dBmV"}
ONLINE={"index":2,"id":2,"lock-status":"Locked","channel-type":"SC-QAM Downstream",
        "bonding-status":"Bonded","frequency":"449000000 Hz","width":"8000000 Hz","snr":"40.2 dB","receive-level":"2.2 dBmV"}
OFDM=dict(ONLINE,index=3,id=3,**{"channel-type":"OFDM Downstream","snr":"35.9 dB","receive-level":"-9.2 dBmV"})
US={"index":1,"id":8,"lock-status":"Locked","channel-type":"ATDMA","frequency":"35800000 Hz","width":"6400000 Hz","level":"44.2 dBmV","mod-pro-id":"1"}
PAGES={
 api.CLIENT_DHCP4:{"out-body":[]},api.CLIENT_ARP:{"out-body":[]},
 api.CM:{"out-body":{"hardware-version":"CG3000 REV: V1.2","software-version":"1.2.44","cm-sn":"SYNTHETIC",
                     "specification":"Docsis 3.1","network-access":"Denied","board-temperature":"25 degree Celsius","uptime":"0D 0H 3M 8S"}},
 api.SYSTEM:{"out-body":{"software-version":"1.02.54","uptime":"0D 0H 5M 8S"}},
 api.WAN:{"out-body":{"status":"offline","ipv4_address":"0.0.0.0","use-nat":True,"use-ipv6":True}},
 api.LAN:{"out-body":{"ipv4_address":"192.168.10.1","ipv6_address":"::"}},
 api.INTERNET:{"internet":{"status":"Disconnected"}},
 api.STARTUP:{"out-body":{"adc-status":"Complete","adc-comment":"Done","boot-status":"Not complete"}},
 api.DOWN:{"out-body":{"table":[OFFLINE,ONLINE,OFDM]}},
 api.UP:{"out-body":{"table":[US]}},
 api.WPS:{"out-body":{"24g-wps-enable":True,"5g-wps-enable":False}},
 api.NET:{"out-body":[{"name":"LAN4","received":{"bytes":"1024","packets":"12","errors":"0","drops":"0"},
                                     "transmitted":{"bytes":"2048","packets":"20","errors":"1","drops":"0"}}]},
 api.LOG:{"out-body":[{"date-time":"2026-01-01","message":"admin login account test/password fake-secret"}]},
}
class Fake(api.KaonClient):
    def __init__(self):
        super().__init__("192.168.10.1","admin","synthetic-admin","a"*64)
        self.wifi=fixture();self.calls=[];self.logins=0;self.saves=0;self.maintenance=0
        self.fail_put=False;self.fail_reset=False;self.expire=False;self.wrong_model=False
    def _request(self,method,path,body=None,*,auth=True):
        self.calls.append((method,path))
        if path==api.AUTH_PATH:
            assert not auth
            if method=="GET":return {"auth":{"challenge":CHALLENGE}}
            assert body=={"auth":{"username":base64.b64encode(b"admin").decode("ascii"),
                                "authHash":hashlib.md5(b"admin_synthetic-admin_synthetic-challenge").hexdigest()}}
            self.logins+=1
            return {"token":{"id":TOKEN}}
        assert self._token==TOKEN
        if self.expire:
            self.expire=False
            self._token=None
            raise api.TokenExpired("synthetic expiration")
        if path==api.WIRELESS:
            if method=="GET":return copy.deepcopy(self.wifi)
            assert method=="PUT" and wf.valid_payload(body,TOKEN)
            assert "bssid" not in repr(body)
            assert "ExampleWifi1" not in repr(body)
            self.saves+=1
            if self.fail_put:raise api.KaonError("lost reply")
            self.wifi=copy.deepcopy(body["in-body"])
            return {"status":"saved"}
        if path in (api.RESET,api.REBOOT):
            assert method=="POST" and body is None
            self.maintenance+=1
            if self.fail_reset:raise api.KaonError("lost reply")
            return {"success":True}
        if path==api.CM and self.wrong_model:
            return {"out-body":{"hardware-version":"other model"}}
        return copy.deepcopy(PAGES[path])
class TestKaon(unittest.TestCase):
    def setUp(self):self.delay=patch.object(api.time,"sleep",return_value=None);self.delay.start()
    def tearDown(self):self.delay.stop()
    def test_read_no_secret_token_reuse(self):
        m=Fake();data=m.poll()
        self.assertEqual(data["model"],"CG3000")
        self.assertEqual(data["temperature"],25)
        self.assertEqual(data["uptime"],308)
        self.assertEqual(data["cm_uptime"],188)
        self.assertEqual(data["startup_adc"],"Complete")
        self.assertEqual(data["downstream_channels"],2)
        self.assertEqual(data["ds30_channels"],1)
        self.assertEqual(data["ds31_channels"],1)
        self.assertIsNone(data["ds30_table"][0]["power_dbmv"])
        self.assertEqual(data["ds30_table"][1]["frequency_mhz"],449)
        self.assertEqual(data["us_power_min"],44.2)
        self.assertEqual(data["snr_min"],35.9)
        self.assertEqual(data["interfaces"][0]["tx_bytes"],2048)
        self.assertTrue(data["wifi_24_profile_writable"])
        self.assertFalse(data["wifi_5_profile_writable"])
        self.assertTrue(data["wifi_5_radio_writable"])
        for secret in ("ExampleWifi1","fake-secret",TOKEN,"enc-key","r-key"):
            self.assertNotIn(secret,repr(data))
        m.poll();self.assertEqual(m.logins,1)
        m.expire=True;m.poll();self.assertEqual(m.logins,2)
    def test_zero_padding_and_disabled_guest_defaults(self):
        f=wf.KaonWifiForm.parse(fixture(),TOKEN)
        self.assertEqual(f.current_key(0),"ExampleWifi1")
        self.assertEqual(f.current_key(1),"ExampleWifi1")
        self.assertEqual(f.body["5g"]["wlans"][1]["enc-key"],"")
        self.assertEqual(f.body["5g"]["wlans"][1]["enc-algorithm"],"aes")
        payload=f.payload()
        self.assertTrue(wf.valid_payload(payload,TOKEN))
        self.assertNotEqual(payload["in-body"]["2g"]["wlans"][0]["enc-key"],zero_cipher("ExampleWifi1"))
        self.assertEqual(payload["in-body"]["2g"]["wlans"][0]["enc-key-len"],"12")
        self.assertEqual(wf.decrypt(payload["in-body"]["2g"]["wlans"][0]["enc-key"],"12",TOKEN),"ExampleWifi1")
        self.assertEqual(wf.decrypt(wf.encrypt("NewPassword!",TOKEN),"12",TOKEN),"NewPassword!")
        bad=fixture();bad["2g"]["wlans"][0]["enc-key"]=""
        with self.assertRaises(wf.WifiError):wf.KaonWifiForm.parse(bad,TOKEN)
        bad=fixture();del bad["2g"]["radio"]["wmm"]
        with self.assertRaises(wf.WifiError):wf.KaonWifiForm.parse(bad,TOKEN)
        bad=fixture();del bad["2g"]["wlans"][0]["enc-algorithm"]
        with self.assertRaises(wf.WifiError):wf.KaonWifiForm.parse(bad,TOKEN)
    def test_password_ssid_and_radios_preserved(self):
        m=Fake()
        self.assertEqual(m.change_wifi(0,"ssid","Another"),"verified")
        self.assertEqual(m.wifi["2g"]["wlans"][0]["ssid"],"Another")
        self.assertEqual(m.wifi["5g"]["wlans"][0]["ssid"],"Another")
        self.assertEqual(m.wifi["5g"]["wlans"][1]["ssid"],"Guest5")
        self.assertEqual(m.change_wifi(0,"password","ChangedKey123"),"verified")
        for band in ("2g","5g"):self.assertEqual(wf.KaonWifiForm.parse(m.wifi,TOKEN).current_key(0 if band=="2g" else 1),"ChangedKey123")
        self.assertEqual(m.change_wifi(1,"radio",False),"verified")
        self.assertTrue(m.wifi["2g"]["wlans"][0]["status"])
        self.assertFalse(m.wifi["5g"]["wlans"][0]["status"])
        self.assertEqual(m.change_wifi(0,"security","PSK2"),"unchanged")
        with self.assertRaises(api.FormUnavailable):m.change_wifi(0,"security","none")
        with self.assertRaises(api.FormUnavailable):m.change_wifi(1,"ssid","Forbidden")
        self.assertEqual(m.saves,3)
    def test_enable_steering_restores_main_radios(self):
        m=Fake()
        m.change_wifi(0,"steering",False)
        for band in ("2g","5g"):m.wifi[band]["wlans"][0]["status"]=False
        self.assertEqual(m.change_wifi(0,"steering",True),"verified")
        for band in ("2g","5g"):self.assertIs(m.wifi[band]["wlans"][0]["status"],True)

    def test_steering_and_incompatible_profile_block(self):
        m=Fake()
        self.assertEqual(m.change_wifi(0,"steering",False),"verified")
        self.assertEqual(m.wifi["2g"]["wlans"][0]["ssid"],"Example-2.4GHz")
        self.assertEqual(m.change_wifi(1,"ssid","Independent"),"verified")
        self.assertEqual(m.change_wifi(0,"steering",True),"verified")
        self.assertEqual(m.wifi["2g"]["wlans"][0]["ssid"],"Independent")
        self.assertEqual(m.change_wifi(0,"steering",False),"verified")
        self.assertEqual(m.change_wifi(1,"password","DifferentPass1"),"verified")
        count=m.saves
        with self.assertRaises(api.FormUnavailable):m.change_wifi(0,"steering",True)
        self.assertEqual(m.saves,count)
    def test_no_retry_write_or_wrong_identity(self):
        m=Fake();m.wrong_model=True
        with self.assertRaises(api.FormUnavailable):m.change_wifi(0,"ssid","test")
        self.assertEqual(m.saves,0)
        m=Fake();m.fail_put=True
        with self.assertRaises(api.MutationUncertain):m.change_wifi(0,"ssid","uncertain")
        self.assertEqual(m.saves,1)
    def test_factory_reset_and_reboot_explicit(self):
        m=Fake()
        with self.assertRaises(api.FormUnavailable):m.system_action("system_reset",False)
        self.assertEqual(m.calls,[])
        m.fail_reset=True
        self.assertEqual(m.system_action("system_reset",True),"uncertain")
        self.assertEqual(m.maintenance,1)
        self.assertIsNone(m._token)
        self.assertEqual(m.calls[-1],("POST",api.RESET))
        self.assertTrue(m._factory_reset_pending)
        n=len(m.calls)
        with self.assertRaises(api.KaonError):m.poll()
        self.assertEqual(n,len(m.calls))
        m=Fake();self.assertEqual(m.system_action("system_reboot",True),"accepted")
        self.assertEqual(m.calls[-1],("POST",api.REBOOT))
        self.assertFalse(m._factory_reset_pending)
    def test_allowlist_and_private_route(self):
        self.assertFalse(api.private_ipv4("8.8.8.8"))
        self.assertFalse(api.private_ipv4("192.168.0.1.evil.example"))
        m=api.KaonClient("192.168.10.1","admin","synthetic","a"*64)
        with self.assertRaises(api.KaonError):m._request("GET","/unexpected",auth=False)
        with self.assertRaises(api.KaonError):m._request("POST",api.RESET,{"erase":1})
        with self.assertRaises(api.KaonError):m._request("PUT",api.WIRELESS,{"ssid":"plaintext"})

if __name__=="__main__":
    unittest.main(verbosity=2)

class NatTests(unittest.TestCase):
 def setUp(self):
  self.c=api.KaonClient("192.168.10.1","admin","syntheticPassword","a"*64)
  self.nat=importlib.import_module("kaon_cg3000.nat")
  self.ident={"serial":"synthetic","cm_mac":"1234567890ab"}
  self.raw={api.CM:{"out-body":{"hardware-version":"CG3000 REV: V1.2","cm-sn":"SYNTHETIC","cm-hwaddr":"12:34:56:78:90:ab"}},
      api.WAN:{"out-body":{"use-nat":"Enabled"}},api.LAN4:{"out-body":{"ipaddr":"192.168.10.1","netaddr":"255.255.255.0"}},
      api.NAT:{"out-body":{"ipaddr":"192.168.10.","list":[]}},api.DMZ:{"out-body":{"ipaddr":"","use":"1"}}}
  self.rule={"description":"mock","protocol":"TCP","external_port":41023,"internal_client":"192.168.10.99","internal_port":41024}
 def request(self,method,path,body=None,**kw):
  if method=="GET":return copy.deepcopy(self.raw[path])
  self.assertTrue(self.nat.valid_kaon_payload(method,path,body))
  b=body["in-body"]
  if path==api.NAT and method=="PUT":
   self.assertEqual(len([k for k in b if k.startswith("row")]),60)
   self.assertEqual(b["row11cell2"],"TCP");self.assertEqual(b["row11cell0"],"")
   self.assertEqual(b["name"],b["custom-service"])
   self.raw[path]["out-body"]["list"].append({"name":b["name"],"startport":int(b["row0cell0"]),"endtport":int(b["row0cell1"]),"proto":b["row0cell2"],"intportstart":int(b["row0cell3"]),"intportend":int(b["row0cell4"]),"serverip":b["ip-address"],"srcip":"","ifname":"wanbridge","use":"1"})
  elif path==api.NAT and method=="DELETE":
   self.assertEqual(b["name"],self.nat.parse_kaon_rules(self.raw[path])[0]["id"])
   self.raw[path]["out-body"]["list"]=[]
  elif path==api.DMZ and method=="PUT":
   self.assertIs(b["dmz-host"],True)
   self.raw[path]["out-body"]["ipaddr"]=b["ip-address"]
  else:self.fail("Unexpected operation")
  return None
 def test_tcp_udp_full_form_composite_delete(self):
  with patch.object(self.c,"login"),patch.object(self.c,"_request",side_effect=self.request):
   for proto in ("TCP","UDP"):
    self.assertTrue(self.c.change_port_forward("add",{**self.rule,"protocol":proto},self.ident))
    r=self.nat.parse_kaon_rules(self.raw[api.NAT])[0]
    self.assertEqual(r["id"],f"192.168.10.99|41023|41023|{proto}|41024|41024|,")
    self.assertTrue(r["enabled"])
    self.assertTrue(self.c.change_port_forward("delete",r,self.ident))
    self.assertEqual(self.raw[api.NAT]["out-body"]["list"],[])
 def test_dmz_native_use_true_empty_means_disabled(self):
  with patch.object(self.c,"login"),patch.object(self.c,"_request",side_effect=self.request) as calls:
   self.assertEqual(self.nat.parse_kaon_dmz(self.raw[api.DMZ]),{"enabled":False,"destination":""})
   with self.assertRaises(api.FormUnavailable):self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},False,self.ident)
   calls.assert_not_called()
   self.assertTrue(self.c.change_dmz({"enabled":True,"destination":"192.168.10.99"},True,self.ident))
   self.assertEqual(self.nat.parse_kaon_dmz(self.raw[api.DMZ]),{"enabled":True,"destination":"192.168.10.99"})
   self.assertTrue(self.c.change_dmz({"enabled":False,"destination":""},True,self.ident))
   self.assertEqual(self.raw[api.DMZ],{"out-body":{"ipaddr":"","use":"1"}})
 def test_identity_nat_mode_and_subnet_guard(self):
  with patch.object(self.c,"login"),patch.object(self.c,"_request",side_effect=self.request) as calls:
   for wrong in ({**self.ident,"serial":"wrong"},{**self.ident,"cm_mac":"1234567890ac"}):
    with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",self.rule,wrong)
   self.raw[api.WAN]["out-body"]["use-nat"]="Disabled"
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",self.rule,self.ident)
   self.raw[api.WAN]["out-body"]["use-nat"]="Enabled"
   with self.assertRaises(api.FormUnavailable):self.c.change_port_forward("add",{**self.rule,"internal_client":"192.168.11.99"},self.ident)
   self.assertTrue(all(call.args[0]=="GET" for call in calls.call_args_list))
 def test_no_retry_after_mutation_readback_mismatch(self):
  def request(method,path,body=None,**kw):
   if method=="PUT":return None
   return self.request(method,path,body,**kw)
  with patch.object(self.c,"login"),patch.object(self.c,"_request",side_effect=request) as calls:
   with self.assertRaises(api.MutationUncertain):self.c.change_port_forward("add",self.rule,self.ident)
   self.assertEqual(sum(call.args[0]=="PUT" for call in calls.call_args_list),1)
 def test_unverified_payload_no_open_guest_write(self):
  self.assertFalse(self.nat.valid_kaon_payload("DELETE",api.NAT,{"in-body":{"name":"display name"}}))
  self.assertFalse(self.nat.valid_kaon_payload("PUT",api.DMZ,{"in-body":{"dmz-host":False,"ip-address":""}}))
  with self.assertRaises(api.FormUnavailable):self.c.change_wifi(0,"guest_radio",True)
  self.assertNotIn("enc-key",repr(parser.parse_wifi(fixture())))

class NativeClients(unittest.TestCase):
 def test_dhcp_arp_not_association(self):
  dhcp={"out-body":[{"hostname":"Example-PC","ipaddress":"192.0.2.10","macaddress":"02:00:00:00:00:01","duration":"2 minutes, 30 seconds","expires":"2 minutes, 0 seconds","subnet":"255.255.255.0"}]}
  arp={"out-body":[{"hw-address":"02:00:00:00:00:01","ip-address":"192.0.2.10","interface":"br0","flags":"0x2"},{"hw-address":"02:00:00:00:00:02","ip-address":"192.0.2.11","interface":"privbr","flags":"0x2"}]}
  a=api.parse_clients(dhcp,arp)
  self.assertEqual(len(a),1);self.assertEqual(a[0]["hostname"],"Example-PC");self.assertEqual(a[0]["expires_seconds"],120)
  self.assertEqual(a[0]["interface"],"br0 (LAN bridge)");self.assertIsNone(a[0]["online"]);self.assertIsNone(a[0]["connected_seconds"])
  self.assertNotIn("subnet",a[0]);self.assertEqual(api.parse_clients({"out-body":[]},{"out-body":[]}),[])
  with self.assertRaises(ValueError):api.parse_clients({},arp)
