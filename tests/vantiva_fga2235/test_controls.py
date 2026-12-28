"""Offline verified-form, AES, SRP, reset safety and HA flow mocks. No sockets."""
from __future__ import annotations
import asyncio
import html
import importlib
import json
import sys
import types
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from test_ont import SimulatedModem, SYSTEM, TOKEN2, api

form_module=importlib.import_module("vantiva_fga2235.wifi_form")
WIFI=form_module.WIFI

def inp(name,value,typ="hidden"):
    return "<input type='"+typ+"' name='"+name+"' value='"+html.escape(value,quote=True)+"'>"

def select(name,value,opts):
    return "<select name='"+name+"'>"+''.join("<option value='"+v+"'"+(" selected='selected'" if v==value else "")+">"+v+"</option>" for v in opts)+"</select>"

def fixture(band,values,steering):
    path=WIFI[band].replace("&","&amp;")
    b=["<form method='post' action='"+path+"'>"]
    defaults={"admin_state":"1","sgi":"1","ap_enabled":"1","ap_broadcast_ssid":"1","ap_isolation":"0",
              "wps_enabled":"1","radius_authent_state":"","radius_account_state":"",
              "radius_authent_secret":"synthetic-unused-radius","radius_account_secret":""}
    for n,v in defaults.items():
        b.append(inp(n,values.get(n,v)))
    for n,v in {"standard":"bgnax","requested_channel":"auto","channelwidth20":"auto","channelwidth40":"auto","channelwidth160":"auto"}.items():
        b.append(select(n,v,[v]))
    if band==0 or not steering:
        if band==0:
            b.append(inp("band_steer_enabled","1" if steering else "0"))
        b.append(inp("ssid",values.get("ssid","Example24"),"text"))
        b.append(select("security",values.get("security","wpa2-wpa3-psk"),["none","wpa2-psk","wpa-wpa2-psk","wpa3-psk","wpa2-wpa3-psk"]))
        b.append(inp("wpa_psk",values.get("wpa_psk","ExampleWifi1"),"password"))
        b.append(inp("wpa3",values.get("wpa3","ExampleWifi1"),"password"))
        b.append(inp("wep_key",""))
        b.append("<input type='checkbox' name='showpass' checked value=''><input type='checkbox' name='showpass' value='yes'>")
    return ''.join(b)+"</form><script>var currentRole = 'admin'; var smartwifi = false; var bandsteerSupport = true;</script>"

def decrypt(value,key):
    blob=bytes.fromhex(value)
    dec=Cipher(algorithms.AES(bytes(key)),modes.CBC(blob[:16])).decryptor()
    data=dec.update(blob[16:])+dec.finalize()
    unpad=padding.PKCS7(128).unpadder()
    return (unpad.update(data)+unpad.finalize()).decode("ascii")

class Fake(SimulatedModem):
    def __init__(self):
        super().__init__()
        self.values=[{},{}]
        self.steering=True
        self.saves=0
        self.actions=0
        self.missing_button=False
        self.uncertain=False
        self.last_post=None
    def _request(self, method,path,form=None,*,status_codes=(200,)):
        if path in WIFI:
            assert self.authorized
            band=WIFI.index(path)
            if method=="GET":
                return fixture(band,self.values[band],self.steering)
            assert method=="POST"
            assert form_module.valid_payload(form)
            self.calls.append((method,path))
            self.saves+=1
            if self.uncertain:
                raise api.OntError("Mock response lost")
            assert form["CSRFtoken"]==TOKEN2
            assert form["radius_authent_secret"]=="synthetic-unused-radius"
            assert form["radius_authent_state"]==""
            self.last_post=dict(form)
            for k,v in form.items():
                if k in form_module.ENCRYPTED:
                    self.values[band][k]=decrypt(v,self._session_key)
                elif k in ("ssid","security","admin_state","ap_enabled","band_steer_enabled"):
                    self.values[band][k]=v
            if "admin_state" in form:self.values[band]["ap_enabled"]=form["admin_state"]
            if "band_steer_enabled" in form:
                self.steering=form["band_steer_enabled"]=="1"
            return fixture(band,self.values[band],self.steering)
        if path in form_module.GUEST and method=="GET":return guest_fixture(form_module.GUEST.index(path),{})
        if path==api.RESET:
            assert self.authorized
            self.calls.append((method,path))
            if method=="GET":
                buttons="" if self.missing_button else '<div id="btn-system-reset">Reset</div><div id="btn-system-reboot">Reboot</div>'
                return '<form method="post" action="modals/system-config-modal.lp">'+buttons+'</form>'
            assert set(form)=={"CSRFtoken","action"} and form["CSRFtoken"]==TOKEN2
            self.actions+=1
            self.last_post=dict(form)
            if self.uncertain: raise api.OntError("Mock response lost")
            return '{"success":true}'
        return super()._request(method,path,form,status_codes=status_codes)

class TestControls(unittest.TestCase):
    def setUp(self):
        self.delay=patch.object(api.time,"sleep",return_value=None)
        self.delay.start()
        for name,val in (("MAIN_VERIFIED",{0:{"radio","ssid","password","security","steering"},1:{"radio","ssid","password","security"}}),("MAIN_SECURITY",{0:{"wpa2-psk","wpa2-wpa3-psk"},1:{"wpa2-psk","wpa2-wpa3-psk"}}),("GUEST_VERIFIED",{0:{"radio","ssid","password","security"},1:{"radio","ssid","password","security"}}),("MAINTENANCE",{"system_reboot","system_reset"})):
            patcher=patch.object(api,name,val);patcher.start();self.addCleanup(patcher.stop)
    def tearDown(self):
        self.delay.stop()
    def test_exact_form_and_aes(self):
        f=form_module.WifiForm.parse(fixture(0,{},True),WIFI[0])
        self.assertTrue(f.profile())
        self.assertTrue(f.radio())
        self.assertTrue(f.steering())
        self.assertNotIn("none",f.security_options())
        self.assertNotIn("wpa-wpa2-psk",f.security_options())
        self.assertEqual(f.values["showpass"],"")
        enc=form_module.encrypt("TestPassword",bytes(32),bytes(16))
        self.assertEqual(enc[:32],"0"*32)
        self.assertEqual(decrypt(enc,bytes(32)),"TestPassword")
        self.assertEqual(decrypt(form_module.encrypt("",bytes(32)),bytes(32)),"")
    def test_reject_unsafe_forms(self):
        html_=fixture(0,{},True)
        for bad in (html_.replace("</form>","<input name='dangerous' value='1'></form>"),
                    html_.replace("smartwifi = false","smartwifi = true"),
                    html_.replace("currentRole = 'admin'","currentRole = 'user'"),
                    html_.replace("ExampleWifi1","********"),
                    html_.replace("name='radius_authent_state' value=''","name='radius_authent_state' value='1'"),
                    html_.replace("</form>","<input name='admin_state' value='1'></form>")):
            with self.assertRaises(form_module.FormError):
                form_module.WifiForm.parse(bad,WIFI[0])
    def test_ssid_keep_psk_and_radius(self):
        m=Fake();m.steering=False
        self.assertEqual(m.change_wifi(0,"ssid","AnotherName"),"verified")
        self.assertEqual(m.saves,1)
        self.assertEqual(m.values[0]["wpa_psk"],"ExampleWifi1")
        self.assertEqual(m.values[0]["wpa3"],"ExampleWifi1")
        self.assertNotIn("ExampleWifi1",m.last_post.values())
        self.assertEqual(m.values[0]["ssid"],"AnotherName")
        self.assertEqual(m.change_wifi(0,"ssid","AnotherName"),"unchanged")
        self.assertEqual(m.saves,1)
        self.assertFalse(m._logged_in)
        self.assertIsNone(m._session_key)
    def test_password_security_and_steering(self):
        m=Fake()
        for band in (0,1):
            with self.assertRaises(api.FormUnavailable):m.change_wifi(band,"ssid","Blocked")
        self.assertEqual(m.saves,0)
        self.assertEqual(m.change_wifi(1,"radio",False),"verified")
        self.assertEqual(m.values[1]["admin_state"],"0")
        with self.assertRaises(api.FormUnavailable):m.change_wifi(0,"radio",False)
        self.assertEqual(m.change_wifi(1,"radio",True),"verified")
        self.assertEqual(m.change_wifi(0,"steering",False),"verified")
        self.assertFalse(m.steering)
        for band in (0,1):
            self.assertEqual(m.change_wifi(band,"password","NewSecret123"),"verified")
            self.assertEqual(m.values[band]["wpa_psk"],"NewSecret123")
            self.assertEqual(m.values[band]["wpa3"],"NewSecret123")
            self.assertEqual(m.change_wifi(band,"security","wpa2-psk"),"verified")
            self.assertEqual(m.values[band]["wpa3"],"NewSecret123")
            with self.assertRaises(api.FormUnavailable):m.change_wifi(band,"security","wpa3-psk")
            self.assertEqual(m.change_wifi(band,"ssid","Independent"+str(band)),"verified")
        self.assertEqual(m.change_wifi(0,"steering",True),"verified")
        self.assertTrue(m.steering)
    def test_uncertain_save_and_poll_capability_no_secret(self):
        m=Fake()
        data=m.poll()
        self.assertTrue(data["wifi_24_radio_writable"])
        self.assertTrue(data["wifi_5_radio_writable"])
        self.assertFalse(data["wifi_5_profile_writable"])
        self.assertNotIn("synthetic-unused-radius",repr(data))
        self.assertNotIn("ExampleWifi1",repr(data))
        self.assertEqual(m.saves,0)
        self.assertEqual(m.actions,0)
        m.uncertain=True
        m.steering=False
        with self.assertRaises(api.MutationUncertain):
            m.change_wifi(0,"ssid","NewNetwork")
        self.assertEqual(m.saves,1)
    def test_reset_confirmation_and_exact_live_button(self):
        m=Fake()
        for bad_action,ack in (("system_reset",False),("system_softReset",True),("system_reset",1)):
            with self.assertRaises(api.FormUnavailable):
                m.system_action(bad_action,ack)
        self.assertEqual(m.calls,[])
        m.missing_button=True
        with self.assertRaises(api.FormUnavailable):
            m.system_action("system_reset",True)
        self.assertEqual(m.actions,0)
        self.assertEqual(m.calls[-1],("POST","/"))
        m.missing_button=False
        self.assertEqual(m.system_action("system_reset",True),"accepted")
        self.assertEqual(m.actions,1)
        self.assertEqual(m.last_post,{"action":"system_reset","CSRFtoken":TOKEN2})
        self.assertEqual(m.calls[-1],("POST",api.RESET))
        self.assertTrue(m._factory_reset_pending)
        count=len(m.calls)
        with self.assertRaises(api.OntError):
            m.poll()
        self.assertEqual(len(m.calls),count)
    def test_uncertain_reset_never_retries_and_reboot(self):
        m=Fake();m.uncertain=True
        self.assertEqual(m.system_action("system_reset",True),"uncertain")
        self.assertEqual(m.actions,1)
        self.assertEqual(m.calls[-1],("POST",api.RESET))
        self.assertTrue(m._factory_reset_pending)
        m=Fake()
        self.assertEqual(m.system_action("system_reboot",True),"accepted")
        self.assertEqual(m.last_post["action"],"system_reboot")
        self.assertFalse(m._factory_reset_pending)
        self.assertEqual(m.calls[-1],("POST",api.RESET))
        self.assertGreater(m._reboot_until,api.time.monotonic())

def guest_fixture(band,values):
    path=form_module.GUEST[band].replace("&","&amp;")
    b=["<form method='post' action='"+path+"'>"]
    defaults={"ap_enabled":"0","ssid":"Guest"+str(band),"ap_broadcast_ssid":"1","ap_isolation":"1",
              "wpa_psk":"GuestKey12345678","wpa3":"GuestKey12345678","wep_key":"",
              "radius_authent_state":"","radius_account_state":""}
    for n,v in defaults.items():b.append(inp(n,values.get(n,v)))
    b.append(select("security",values.get("security","wpa2-psk"),["none","wpa2-psk","wpa-wpa2-psk","wpa3-psk","wpa2-wpa3-psk"]))
    b.append(inp("showpass",""))
    return "".join(b)+"</form><script>var currentRole = 'admin'; var smartwifi = false; var bandsteerSupport = false;</script>"

class GuestFake(Fake):
    def __init__(self):
        super().__init__()
        self.guests=[{},{}]
        self.unrelated_change=False
    def _request(self,method,path,form=None,*,status_codes=(200,)):
        if path in form_module.GUEST:
            assert self.authorized
            b=form_module.GUEST.index(path)
            if method=="GET":return guest_fixture(b,self.guests[b])
            assert method=="POST"
            assert form_module.valid_payload(form,path)
            assert not form_module.valid_payload(form,WIFI[b])
            self.saves+=1
            if self.uncertain:raise api.OntError("Mock response lost")
            self.last_post=dict(form)
            self.guests[b].update({k:decrypt(v,self._session_key) if k in form_module.ENCRYPTED else v for k,v in form.items() if k in form_module.GUEST_ALLOWED})
            if self.unrelated_change:self.guests[1-b]["ssid"]="ChangedOther"
            return guest_fixture(b,self.guests[b])
        return super()._request(method,path,form,status_codes=status_codes)

class TestGuestControls(unittest.TestCase):
    def setUp(self):
        self.delay=patch.object(api.time,"sleep",return_value=None)
        self.delay.start()
        for name,val in (("MAIN_VERIFIED",{0:{"radio","ssid","password","security","steering"},1:{"radio","ssid","password","security"}}),("MAIN_SECURITY",{0:{"wpa2-psk","wpa2-wpa3-psk"},1:{"wpa2-psk","wpa2-wpa3-psk"}}),("GUEST_VERIFIED",{0:{"radio","ssid","password","security"},1:{"radio","ssid","password","security"}}),("MAINTENANCE",{"system_reboot","system_reset"})):
            patcher=patch.object(api,name,val);patcher.start();self.addCleanup(patcher.stop)
    def tearDown(self):self.delay.stop()
    def test_guest_form_isolated_payload(self):
        f=form_module.WifiForm.parse(guest_fixture(0,{}),form_module.GUEST[0])
        self.assertTrue(f.profile())
        body=f.payload(TOKEN2,bytes(32))
        self.assertTrue(form_module.valid_payload(body,form_module.GUEST[0]))
        self.assertFalse(form_module.valid_payload(body,WIFI[0]))
        for field in ("admin_state","band_steer_enabled","radius_authent_secret"):
            with self.assertRaises(form_module.FormError):
                form_module.WifiForm.parse(guest_fixture(0,{}).replace("</form>",inp(field,"0")+"</form>"),form_module.GUEST[0])
        with self.assertRaises(form_module.FormError):
            form_module.WifiForm.parse(guest_fixture(0,{}).replace("bandsteerSupport = false","bandsteerSupport = true"),form_module.GUEST[0])
        read_only=form_module.WifiForm.parse(guest_fixture(0,{}),form_module.GUEST[0],snapshot=True)
        with self.assertRaises(form_module.FormError):read_only.payload(TOKEN2,bytes(32))
    def test_guest_toggle_and_ssid_guard(self):
        m=GuestFake()
        self.assertEqual(m.change_wifi(0,"guest_radio",True),"verified")
        self.assertEqual(m.guests[0]["ap_enabled"],"1")
        self.assertEqual(m.guests[0]["ap_isolation"],"1")
        self.assertEqual(m.guests[0]["wpa_psk"],"GuestKey12345678")
        self.assertNotIn("GuestKey12345678",m.last_post.values())
        with self.assertRaises(api.FormUnavailable):m.change_wifi(0,"guest_ssid","BlockedWhileOn")
        self.assertEqual(m.change_wifi(0,"guest_radio",False),"verified")
        self.assertEqual(m.change_wifi(0,"guest_ssid","New Guest 24"),"verified")
        self.assertEqual(m.saves,3)
        self.assertEqual(m.guests[1],{})
        self.assertEqual(m.values,[{},{}])
        m.guests[0]["ap_isolation"]="0"
        with self.assertRaises(api.FormUnavailable):m.change_wifi(0,"guest_radio",True)
        self.assertEqual(m.saves,3)
    def test_both_guest_toggle_and_restore(self):
        for band in (0,1):
            m=GuestFake()
            original=guest_fixture(band,{})
            self.assertEqual(m.change_wifi(band,"guest_radio",True),"verified")
            self.assertEqual(m.change_wifi(band,"guest_radio",False),"verified")
            self.assertEqual(guest_fixture(band,m.guests[band]),original)
            self.assertEqual(m.guests[1-band],{})
            self.assertEqual(m.saves,2)
            self.assertFalse(m._logged_in)
            self.assertIsNone(m._session_key)
    def test_disabled_each_guest_name_and_password_preserves_both_keys(self):
        for band in (0,1):
            m=GuestFake()
            original=guest_fixture(1-band,{})
            self.assertEqual(m.change_wifi(band,"guest_ssid","New Guest "+str(band)),"verified")
            self.assertEqual(m.change_wifi(band,"guest_password","SyntheticChanged123"),"verified")
            self.assertEqual(m.guests[band]["wpa_psk"],"SyntheticChanged123")
            self.assertEqual(m.guests[band]["wpa3"],"SyntheticChanged123")
            self.assertNotIn("SyntheticChanged123",m.last_post.values())
            self.assertEqual(guest_fixture(1-band,m.guests[1-band]),original)
            m.guests[band]["wpa3"]="DifferentKey123"
            with self.assertRaises(api.FormUnavailable):m.change_wifi(band,"guest_password","AnotherTestKey123")
            self.assertEqual(m.saves,2)
    def test_verified_guest_mixed_mode_only_while_disabled(self):
        for band in (0,1):
            m=GuestFake()
            original=guest_fixture(band,{})
            self.assertEqual(m.change_wifi(band,"guest_security","wpa2-wpa3-psk"),"verified")
            self.assertEqual(m.guests[band]["wpa_psk"],"GuestKey12345678")
            self.assertEqual(m.guests[band]["wpa3"],"GuestKey12345678")
            self.assertEqual(m.change_wifi(band,"guest_radio",True),"verified")
            self.assertEqual(m.change_wifi(band,"guest_radio",False),"verified")
            with self.assertRaises(api.FormUnavailable):m.change_wifi(band,"guest_security","wpa3-psk")
            self.assertEqual(m.change_wifi(band,"guest_security","wpa2-psk"),"verified")
            self.assertEqual(guest_fixture(band,m.guests[band]),original)
            self.assertEqual(m.saves,4)
    def test_guest_uncertain_no_retry(self):
        m=GuestFake()
        m.unrelated_change=True
        with self.assertRaises(api.MutationUncertain):m.change_wifi(0,"guest_radio",True)
        self.assertEqual(m.saves,1)
        self.assertFalse(m._logged_in)

class TestActualFGA2235Capabilities(unittest.TestCase):
    def test_no_unverified_operations(self):
        m=GuestFake()
        self.assertEqual(api.MAINTENANCE,set())
        with self.assertRaises(api.FormUnavailable):m.system_action("system_reset",True)
        with self.assertRaises(api.FormUnavailable):m.system_action("system_reboot",True)
        with self.assertRaises(api.FormUnavailable):m.change_wifi(0,"guest_security","wpa3-psk")
        self.assertEqual(m.saves,0)
        self.assertEqual(m.actions,0)
        self.assertFalse(m._logged_in)
if __name__=="__main__":
    unittest.main(verbosity=2)
