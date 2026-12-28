"""Known FGA2233 browser SAVE schema. No secret values leave the local client."""
from __future__ import annotations

import re
import secrets
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from .parser import _parse

WIFI = ("/modals/wireless-modal.lp?radio=radio_2G&iface=wl0",
        "/modals/wireless-modal.lp?radio=radio_5G&iface=wl1")
GUEST = ("/modals/wireless-modal.lp?radio=radio_2G&iface=wl0_1",
         "/modals/wireless-modal.lp?radio=radio_5G&iface=wl1_1")
GUEST_REQUIRED=frozenset("ap_enabled ssid ap_broadcast_ssid ap_isolation security wpa_psk wpa3 wep_key radius_authent_state radius_account_state".split())
GUEST_ALLOWED=GUEST_REQUIRED|{"showpass"}
ALLOWED = frozenset("admin_state standard requested_channel channel1213 channelwidth20 channelwidth40 channelwidth160 sgi ap_enabled ssid ap_broadcast_ssid ap_isolation security wpa_psk wpa3 showpass wep_key radius_authent_ip radius_authent_port radius_authent_secret radius_account_ip radius_account_port radius_account_secret wps_enabled band_steer_enabled radius_authent_state radius_account_state".split())
REQUIRED = frozenset("admin_state standard requested_channel channelwidth20 channelwidth40 channelwidth160 sgi ap_enabled ap_broadcast_ssid ap_isolation wps_enabled radius_authent_state radius_account_state".split())
PERSONAL = ("wpa2-psk","wpa3-psk","wpa2-wpa3-psk","wpa-wpa2-psk")
ENCRYPTED = frozenset(("wpa_psk","wpa3","wep_key"))
CSRF_RE = re.compile(r"[0-9a-fA-F]{16,128}")

class FormError(ValueError):
    """Fixed sanitized validation error (never contains raw HTML or values)."""
    def __init__(self):
        super().__init__("ONT Wi-Fi form differs from the verified writable format")

def _no_controls(v):
    return not any(ord(ch)<32 or 127<=ord(ch)<=159 for ch in v)

def valid_ssid(v):
    return isinstance(v,str) and bool(v.strip()) and len(v.encode("utf-8"))<=32 and _no_controls(v)

def valid_password(v):
    return isinstance(v,str) and 8<=len(v)<=63 and all(32<=ord(c)<=126 for c in v)

def visible_key(v):
    if not valid_password(v) or not v.strip() or re.fullmatch(r"[\*•●·]+|[xX]+",v) or v.strip().lower() in (
            "not available","not supported","undefined","redacted","password hidden","<hidden>"):
        return None
    return v

def bool_value(v): return v in ("0","1")

def encrypt(value: str, key, iv: bytes | None=None) -> str:
    """IV prefix then AES-256-CBC PKCS7 ciphertext, hex, as browser SAVE."""
    if not isinstance(key,(bytes,bytearray)) or len(key)!=32 or not isinstance(value,str) or not all(32<=ord(c)<=126 for c in value):
        raise FormError()
    iv=secrets.token_bytes(16) if iv is None else iv
    if len(iv)!=16:
        raise FormError()
    pad=padding.PKCS7(128).padder()
    padded=pad.update(value.encode("ascii"))+pad.finalize()
    enc=Cipher(algorithms.AES(bytes(key)),modes.CBC(iv)).encryptor()
    return (iv+enc.update(padded)+enc.finalize()).hex()

class WifiForm:
    def __init__(self):
        self.values={}
        self.options={}
        self.path=None
        self.snapshot=False

    @classmethod
    def parse(cls,html,path,*,snapshot=False):
        guest=path in GUEST
        if path not in (*WIFI,*GUEST) or not isinstance(html,str) or len(html)>500_000:
            raise FormError()
        if not (re.search(r"""\bvar\s+currentRole\s*=\s*['"]admin['"]""",html,re.I|re.S)
                and re.search(r"\bvar\s+smartwifi\s*=\s*false\b",html,re.I|re.S)
                and re.search(r"\bvar\s+bandsteerSupport\s*=\s*"+("false" if guest else "(?:true|false)" if snapshot else "true")+r"\b",html,re.I|re.S)):
            raise FormError()
        # A fresh native single POST form; ignore scripts/comments.
        raw=re.sub(r"<!--.*?-->|<script\b[^>]*>.*?</script>","",html,flags=re.I|re.S)
        forms=[n for n in _parse(raw) if n.tag=="form"]
        if len(forms)!=1 or forms[0].attrs.get("action")!=path or (forms[0].attrs.get("method") or "").lower()!="post":
            raise FormError()
        out=cls()
        out.path=path
        out.snapshot=snapshot
        allowed=GUEST_ALLOWED if guest else ALLOWED
        for node in forms[0].descendants():
            if node.tag not in ("input","select","textarea","button"):
                continue
            a=node.attrs
            name=a.get("name")
            if not name or "disabled" in a:
                continue
            if node.tag=="input":
                typ=(a.get("type") or "text").lower()
                if typ in ("button","submit","reset","file","image"):
                    continue
                if typ in ("checkbox","radio") and "checked" not in a:
                    continue
                if typ not in ("text","password","hidden","checkbox","radio"):
                    raise FormError()
                value=a.get("value", "on" if typ in ("checkbox","radio") else "")
            elif node.tag=="select":
                if "multiple" in a:
                    raise FormError()
                opts=[];selected=[]
                for opt in node.descendants():
                    if opt.tag!="option" or "disabled" in opt.attrs:
                        continue
                    v=opt.attrs.get("value",opt.text())
                    opts.append(v)
                    if "selected" in opt.attrs:
                        selected.append(v)
                if not opts or len(selected)>1:
                    raise FormError()
                out.options[name]=opts
                value=(selected or opts)[0]
            elif node.tag=="button" and (a.get("type") or "submit").lower() in ("button","submit","reset"):
                continue
            else:
                raise FormError()
            if (name not in allowed or name in out.values or not isinstance(value,str)
                    or len(value)>512 or not _no_controls(value)):
                raise FormError()
            # Actual firmware permits unicode SSIDs only; do not silently
            # change encoding of any other field while serializing.
            if name!="ssid" and not value.isascii():
                raise FormError()
            out.values[name]=value
        if guest:
            if not GUEST_REQUIRED<=out.values.keys() or not bool_value(out.values.get("ap_enabled")) or not bool_value(out.values.get("ap_isolation")) or not bool_value(out.values.get("ap_broadcast_ssid")):
                raise FormError()
        elif not snapshot and (not REQUIRED<=out.values.keys() or not bool_value(out.values.get("admin_state")) or not bool_value(out.values.get("ap_enabled"))):
            raise FormError()
        elif snapshot and not {"admin_state","ap_enabled"}<=out.values.keys():
            raise FormError()
        if "ssid" in out.values:
            if not snapshot and (not {"security","wpa_psk","wpa3","wep_key"}<=out.values.keys() or out.values.get("security") not in PERSONAL or out.current_key() is None):
                raise FormError()
        elif any(k in out.values for k in ("security","wpa_psk","wpa3")):
            raise FormError()
        # Some actual admin forms contain a nonempty dormant RADIUS secret.
        # It is preserved verbatim over pinned TLS; never displayed or persisted.
        for k in ("radius_authent_state","radius_account_state"):
            if not snapshot and out.values.get(k) not in ("","0"):
                raise FormError()
        for k in ENCRYPTED:
            v=out.values.get(k)
            if not snapshot and v and (not all(32<=ord(c)<=126 for c in v) or re.fullmatch(r"\*+",v)):
                raise FormError()
        return out

    def current_key(self):
        mode=self.values.get("security")
        a=visible_key(self.values.get("wpa_psk"))
        b=visible_key(self.values.get("wpa3"))
        if mode=="wpa3-psk": return b
        if mode=="wpa2-wpa3-psk": return a if a is not None and a==b else None
        if mode in ("wpa2-psk","wpa-wpa2-psk"): return a
        return None

    def profile(self):
        return "ssid" in self.values and self.current_key() is not None

    def radio(self):
        return bool_value(self.values.get("admin_state"))

    def steering(self):
        return bool_value(self.values.get("band_steer_enabled"))

    def security_options(self):
        return [v for v in self.options.get("security",[]) if v in PERSONAL and not (
            self.values.get("band_steer_enabled")=="1" and v=="wpa-wpa2-psk")]

    def _set_active_key(self,mode,key):
        if not valid_password(key):
            raise FormError()
        if mode!="wpa3-psk":
            self.values["wpa_psk"]=key
        if mode in ("wpa3-psk","wpa2-wpa3-psk"):
            self.values["wpa3"]=key

    def change(self,field,wanted):
        if field in ("radio","steering","guest_radio"):
            name="ap_enabled" if field=="guest_radio" else "admin_state" if field=="radio" else "band_steer_enabled"
            if not bool_value(self.values.get(name)) or type(wanted) is not bool:
                raise FormError()
            v="1" if wanted else "0"
            if self.values[name]==v:
                return False
            self.values[name]=v
        elif field=="ssid":
            if not self.profile() or not valid_ssid(wanted):
                raise FormError()
            if self.values["ssid"]==wanted: return False
            self.values["ssid"]=wanted
        elif field=="password":
            if not self.profile() or not valid_password(wanted): raise FormError()
            if self.current_key()==wanted: return False
            self._set_active_key(self.values["security"],wanted)
        elif field=="security":
            if not self.profile() or wanted not in self.security_options(): raise FormError()
            if self.values["security"]==wanted: return False
            key=self.current_key()
            self.values["security"]=wanted
            self._set_active_key(wanted,key)
        else:
            raise FormError()
        return True

    def payload(self,csrf,key):
        if self.snapshot or not CSRF_RE.fullmatch(csrf or ""):
            raise FormError()
        body={"action":"SAVE","fromModal":"YES","CSRFtoken":csrf}
        for n,v in self.values.items():
            body[n]=encrypt(v,key) if n in ENCRYPTED else v
        if not valid_payload(body,self.path):
            raise FormError()
        return body

    def matches(self,field,wanted):
        if field=="ssid": return self.values.get("ssid")==wanted
        if field=="password": return self.current_key()==wanted
        if field=="security": return self.values.get("security")==wanted
        if field in ("radio","steering","guest_radio"):
            return self.values.get("ap_enabled" if field=="guest_radio" else "admin_state" if field=="radio" else "band_steer_enabled")==("1" if wanted else "0")
        return False

def valid_payload(value,path=None):
    if not isinstance(value,dict) or value.get("action")!="SAVE" or value.get("fromModal")!="YES" or not isinstance(value.get("CSRFtoken"),str) or not CSRF_RE.fullmatch(value["CSRFtoken"]):
        return False
    required,allowed=(GUEST_REQUIRED,GUEST_ALLOWED) if path in GUEST else (REQUIRED,ALLOWED)
    if not required<=value.keys() or not set(value)<=allowed|{"action","fromModal","CSRFtoken"}:
        return False
    for name,v in value.items():
        if not isinstance(v,str) or len(v)>2048:
            return False
        if name in ENCRYPTED and (not re.fullmatch(r"[0-9a-f]{64,}",v) or len(v)%32):
            return False
    return True
