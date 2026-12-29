"""Offline regression: exact sanitized Technicolor HTML and independent SRP mock."""
from datetime import datetime
import hashlib
import importlib
from pathlib import Path
import sys
import types
import unittest

PACKAGE=Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"vantiva_fga2235"
# Test actual standalone API/parser without importing Home Assistant or its config flow.
pkg=types.ModuleType("vantiva_fga2235")
pkg.__path__=[str(PACKAGE)]
sys.modules[pkg.__name__]=pkg
api=importlib.import_module("vantiva_fga2235.api")
parser=importlib.import_module("vantiva_fga2235.parser")

def pair(name,value):
    return '<div class="control-group"><label class="control-label">'+name+'</label><div class="controls"><span class="simple-desc">'+value+'</span></div></div>'

SYSTEM="".join(pair(k,v) for k,v in (
 ("Product Name","Magenta Home Box"),("Production SN","CP12345678"),("Serial Number","AABBCCDDEEFF0011"),("MAC Address","02:00:00:00:00:01"),("Manufacturer Name","FGA2235"),("Product Vendor","Technicolor"),
 ("Software Version","Test.1"),("Firmware Version","Test Firmware"),
 ("Uptime since last reboot","6 minutes 40 seconds"),("Memory Usage","74 %"),
 ("CPU Usage","12 %"),("Reboot Cause","Power on")))
GPON="".join(pair(k,v) for k,v in (
 ("Serial Number","AABBCCDDEEFF0011"),
 ("Link Status",'<div class="light orange"></div>NoSignal'),("Optical Transceiver Type","DIPLEXER"),
 ("Tx Power [dBm]","-99.0"),("Rx RSSI   [dBm]","-99.000000"),
 ("Tx Laser Bias [mA]","0"),("Device Vcc [V]","3.2448"),("Device Temperature [C]","24.28125")))
INTERNET="".join(pair(k,v) for k,v in (
 ("Status","Disconnected"),("IPv4 address",""),("Gateway",""),("Online Duration","00:00:00:00")))
LAN='<input type="text" name="localdevIP" value="192.168.10.1"><input name="localdevmask" value="255.255.255.0"><input type="hidden" name="dhcpv4State" value="1">'
WIFI='''<input type="hidden" name="admin_state" value="1"><input type="hidden" name="ap_enabled" value="1">
<input type="text" name="ssid" value="SAMPLE_WIFI"><input type="password" name="key" value="DONT_RETAIN">
<input type="hidden" name="band_steer_enabled" value="1">
<select name="security"><option value="none">None</option><option value="wpa2-psk">WPA2 PSK</option>
<option value="wpa2-wpa3-psk" selected="selected">WPA2-WPA3-PSK</option></select>'''+pair("Current channel","6")
DIAG=pair("WAN Available","No")+pair("IP Version 6 Address","")
NETWORK='<table><tr><td data-title="Interface">Port 1</td><td data-title="Connected Status"><p class="socket-legend">Connected<p><p class="socket-legend">1000 Mbps</td><td data-title="Rx Bytes">647.51 kB</td><td data-title="Tx Bytes">947.76 kB</td><td data-title="Rx Packets">5844</td><td data-title="Tx Packets">2155</td><td data-title="Rx Errors">0</td><td data-title="Tx Errors">0</td></tr><tr><td data-title="Interface">WiFi-2.4Ghz</td><td data-title="Connected Status">Not connected</td><td data-title="Rx Bytes">10 kB</td></tr></table>'
INTERNET+= '<div class="control-group"><label class="control-label">Bytes</label><div class="controls"><span id="Bytes" class="span2 simple-desc"><i class="icon-upload icon-large gray"></i>10 kB <i class="icon-download icon-large gray"></i> Bytes</span></div></div>' 
TOKEN1="1"*64
TOKEN2="2"*64

PAGES={
 "/modals/ipv6devices-modal.lp":"",
 "/modals/system-info-modal.lp":SYSTEM,"/modals/gpon-info-modal.lp":GPON,
 "/modals/internet-modal.lp":INTERNET,"/modals/ethernet-modal.lp":LAN,
 "/modals/wireless-modal.lp?radio=radio_2G&iface=wl0":WIFI,
 "/modals/wireless-modal.lp?radio=radio_5G&iface=wl1":'<input name="admin_state" value="1"><input name="ap_enabled" value="1">',
 "/modals/wireless-modal.lp?radio=radio_2G&iface=wl0_1":'<input name="ap_enabled" value="0">',
 "/modals/wireless-modal.lp?radio=radio_5G&iface=wl1_1":'<input name="ap_enabled" value="0">',
 "/modals/diagnostics-connection-modal.lp":DIAG,
 "/modals/diagnostics-network-modal.lp":NETWORK,
}

class SimulatedModem(api.FGA2235Client):
    """Server proof by independently calculating the server-side shared secret."""
    def __init__(self):
        super().__init__("192.168.1.1","admin","synthetic-not-real","a"*64,"AABBCCDDEEFF0011","020000000001")
        self.calls=[]
        self.expect=None
        self.server=None
        self.authorized=False
        self.bad_proof=False
    def _request(self, method,path,form=None,*,status_codes=(200,)):
        self.calls.append((method,path))
        if method=="GET" and path=="/":
            token=TOKEN2 if self.authorized else TOKEN1
            return '<meta name="CSRFtoken" content="'+token+'">'
        if method=="POST" and path=="/authenticate":
            assert form["CSRFtoken"]==TOKEN1
            if "A" in form:
                assert form["I"]=="admin"
                A=int(form["A"],16)
                salt=bytes.fromhex("0102030405060708090a0b0c0d0e0f10")
                n,g=api.N,api.G
                H=lambda b:hashlib.sha256(b).digest()
                x=int.from_bytes(H(salt+H(b"admin:synthetic-not-real")),"big")
                v=pow(g,x,n)
                b=982374298374982374982374982374
                B=(api.K_MULTIPLIER*v+pow(g,b,n))%n
                u=int.from_bytes(H(A.to_bytes(256,"big")+B.to_bytes(256,"big")),"big")
                S=pow((A*pow(v,u,n))%n,b,n)
                secret=H(S.to_bytes((S.bit_length()+7)//8,"big"))
                a_bytes=bytes.fromhex(form["A"])
                B_bytes=B.to_bytes((B.bit_length()+7)//8,"big")
                self.expect=H(api.PROOF_PREFIX+H(b"admin")+salt+a_bytes+B_bytes+secret)
                self.server=H(a_bytes+self.expect+secret).hex()
                return api.json.dumps({"s":salt.hex(),"B":B_bytes.hex()})
            if form["M"] != self.expect.hex():
                return '{"error":"invalid"}'
            if self.bad_proof:
                return '{"M":"'+"0"*64+'"}'
            self.authorized=True
            return api.json.dumps({"M":self.server.upper()})
        if method=="POST" and path=="/":
            assert form == {"CSRFtoken":TOKEN2,"do_signout":"1"}
            self.authorized=False
            return ""
        assert self.authorized, "attempted data read without authenticated session"
        assert method=="GET"
        return PAGES[path]

class TestOnt(unittest.TestCase):
    def test_exact_model_and_saved_identity(self):
        for changed in (SYSTEM.replace("FGA2235","FGA2233"),SYSTEM.replace("Magenta Home Box","Unknown Box"),SYSTEM.replace("AABBCCDDEEFF0011","bad"),SYSTEM.replace("02:00:00:00:00:01","bad")):
            with self.assertRaises(ValueError):api.parse_system(changed)
        m=SimulatedModem()
        m.expected_serial="FFFFFFFFFFFFFFFF"
        with self.assertRaises(api.FormUnavailable):m.poll()
        self.assertFalse(m._logged_in)
        m=SimulatedModem()
        m.expected_mac="020000000099"
        with self.assertRaises(api.FormUnavailable):m.poll()
        self.assertFalse(m._logged_in)
    def test_srp_and_read_only_poll(self):
        client=SimulatedModem()
        data=client.poll()
        self.assertEqual(data["model"],"FGA2235MAG")
        self.assertEqual(data["uptime"],400)
        self.assertEqual(data["cpu_usage"],12)
        self.assertEqual(data["memory_usage"],74)
        self.assertEqual(data["pon_status"],"NoSignal")
        self.assertIsNone(data["rx_power"])
        self.assertIsNone(data["tx_power"])
        self.assertAlmostEqual(data["voltage"],3.2448)
        self.assertAlmostEqual(data["temperature"],24.28125)
        self.assertEqual(data["lan_ipv4"],"192.168.10.1")
        self.assertEqual(data["dhcpv4_status"],"Bekapcsolva")
        self.assertEqual(data["wifi_24_ssid"],"SAMPLE_WIFI")
        self.assertEqual(data["wifi_24_security"],"WPA2-WPA3-PSK")
        self.assertEqual(data["wifi_24_channel"],6)
        self.assertEqual(data["net_port1_rx_bytes"],647510)
        self.assertEqual(data["net_port1_tx_bytes"],947760)
        self.assertEqual(data["net_port1_status"],"Connected")
        self.assertEqual(data["net_port1_speed"],1000)
        self.assertEqual(data["net_wifi24_status"],"Not connected")
        self.assertEqual(data["net_wifi24_rx_bytes"],10000)
        self.assertEqual(data["wan_bytes_tx"],10000)
        self.assertIsNone(data["wan_bytes_rx"])
        self.assertNotIn("wifi_5_security",data)
        self.assertNotIn("DONT_RETAIN",repr(data))
        self.assertIsInstance(data["last_success"],datetime)
        self.assertEqual(client.calls[0],("GET","/"))
        self.assertEqual(client.calls[-1],("POST","/"))
        self.assertEqual([x for x in client.calls if x[0]=="POST"],
                         [("POST","/authenticate"),("POST","/authenticate"),("POST","/")])
        self.assertFalse(client.authorized)
    def test_bad_server_proof_stops(self):
        client=SimulatedModem()
        client.bad_proof=True
        with self.assertRaises(api.AuthenticationError):
            client.poll()
        self.assertEqual(len(client.calls),3)
    def test_bad_public_key(self):
        with self.assertRaises(api.AuthenticationError):
            api.proof("admin","sample",11,"00","00")
    def test_scope_and_controls(self):
        self.assertFalse(api.private_ipv4("8.8.8.8"))
        self.assertFalse(api.private_ipv4("0.0.0.0"))
        self.assertFalse(api.private_ipv4("192.168.1.1.evil.example"))
        self.assertTrue(api.private_ipv4("192.168.1.1"))
        client=api.FGA2235Client("192.168.1.1","admin","sample","a"*64)
        with self.assertRaises(api.OntError):
            client._request("POST","/modals/wireless-modal.lp",{"save":"1"})
        with self.assertRaises(api.OntError):
            client._request("POST","/",{"do_signout":"0","CSRFtoken":TOKEN1})
    def test_valid_power(self):
        data=parser.parse_gpon(pair("Link Status","O5")+pair("Tx Power [dBm]","2.44")+pair("Rx RSSI [dBm]","-19.25"))
        self.assertEqual(data["rx_power"],-19.25)
        self.assertEqual(data["tx_power"],2.44)
    def test_guest_and_unknown(self):
        data=parser.parse_wifi('<input name="ap_enabled" value="0"><input name="ssid" type="password" value="NOT_SSID">',"guest_5")
        self.assertEqual(data,{"guest_5_ap_status":"Kikapcsolva"})
        with self.assertRaises(ValueError):
            parser.parse_system(pair("Product Name","Other Device"))

if __name__=="__main__":
    unittest.main(verbosity=2)


class NativeClients(unittest.TestCase):
    def table(self, rows):
        heads=("Status","Hostname","IPv4","MAC Address","Interface","Connected Time","Expires In","IPv6","IPv6 Link Local Addr","Priority","Priority")
        return "<table><tr>"+"".join("<th>"+h+"</th>" for h in heads)+"</tr>"+"".join("<tr>"+"".join('<td data-title="'+head+'">'+str(val)+"</td>" for head,val in zip(heads,row))+"</tr>" for row in rows)+"</table>"
    def test_native_client_rows(self):
        row=['<span class="simple-desc"><div class="light green"></div></span>','Example-PC','192.0.2.10','02:00:00:00:00:01','Ethernet Port1','1 minute 46 seconds','23 hours 58 minutes 11 seconds','2001:db8::1','fe80::1','','']
        other=['<div class="light orange"></div>','Example-WiFi','192.0.2.11','02:00:00:00:00:02','WiFi','','','','','','']
        a,b=parser.parse_clients(self.table([row,other]))
        self.assertEqual(a["connected_seconds"],106)
        self.assertEqual(a["expires_seconds"],86291)
        self.assertEqual(a["interface"],"Ethernet Port1")
        self.assertEqual(a["ipv6"],"2001:db8::1")
        self.assertEqual(a["ipv6_link_local"],"fe80::1")
        self.assertIs(a["online"],True)
        self.assertIsNone(b["online"])
        self.assertEqual(parser.parse_clients(self.table([])),[])
        with self.assertRaises(ValueError):parser.parse_clients(self.table([row,row]))
        with self.assertRaises(ValueError):parser.parse_clients("<table></table>")
        with self.assertRaises(ValueError):parser.parse_clients(self.table([row[:-1]]))

    def test_alternate_verified_production_serial_length(self):
        base="".join(pair(k,v) for k,v in (("Product Name","Magenta Home Box"),("Manufacturer Name","FGA2235"),("Product Vendor","Technicolor"),("Serial Number","A"*16),("MAC Address","02:00:00:00:00:01"),("Production SN","TESTABCDE12")))
        self.assertEqual(parser.parse_system(base)["production_serial"],"TESTABCDE12")
        with self.assertRaises(ValueError):parser.parse_system(base.replace("TESTABCDE12","TESTABCDE123"))
