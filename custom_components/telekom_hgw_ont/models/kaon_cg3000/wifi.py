"""Known KAON CG3000 native full Wi-Fi form and local AES key encoding."""
from __future__ import annotations
import base64
import binascii
import re
from copy import deepcopy
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_WLAN_INT=frozenset(("id","ssid_id"))
_WLAN_BOOL=frozenset(("status","hidden","isolate"))
_WLAN_STR=frozenset("ssid enc-method osen preauth reauth rekey r-server-ip r-server-port enc-algorithm pmf r-key r-key-len enc-key enc-key-len max-clients".split())
_WLAN_SET=_WLAN_INT|_WLAN_BOOL|_WLAN_STR
_RADIO_INT=frozenset(("id","bandwidth","channel","txpwr"))
_RADIO_COMMON_BOOL=frozenset(("wmm-adv","wmf","wmm","airtime-frame"))
_RADIO_FIELDS={
    "2g":_RADIO_INT|_RADIO_COMMON_BOOL|{"obss","sideband"},
    "5g":_RADIO_INT|_RADIO_COMMON_BOOL|{"dfs"},
}
_SEEN_MODES=frozenset(("none","WPA","PSK","WPA2","PSK2","WPAWPA2"))
_IV=b"0000000000000000"

class WifiError(ValueError):
    def __init__(self):
        super().__init__("KAON writable Wi-Fi schema differs from validated form")

def _key(token):
    if not isinstance(token,str) or len(token)<16:
        raise WifiError()
    v=token[:16].encode("utf-8")
    if len(v)!=16:raise WifiError()
    return v

def _safe(v):
    return isinstance(v,str) and len(v)<=4096 and not any(ord(c)<32 or 127<=ord(c)<=159 for c in v)

def valid_ssid(value):
    return _safe(value) and bool(value.strip()) and len(value.encode("utf-8"))<=32

def valid_password(value):
    return isinstance(value,str) and 8<=len(value)<=63 and all(32<=ord(c)<=126 for c in value) and bool(value.strip()) and not re.fullmatch(r"[\*]+|[xX]+",value)

def decrypt(ciphertext,length,token):
    """Validate existing ciphertext in the same authenticated session; never expose it."""
    if ciphertext=="" and length in ("","0"):
        return ""
    if not isinstance(length,str) or not re.fullmatch(r"\d{1,3}",length):
        raise WifiError()
    n=int(length)
    if n>128 or not isinstance(ciphertext,str):
        raise WifiError()
    if not ciphertext and n==0:
        return ""
    if not ciphertext or len(ciphertext)>4096:
        raise WifiError()
    try:
        # Firmware GET appends line whitespace to the base64 string and
        # can report padded length (16) for a 12-byte NUL-padded key.
        raw=base64.b64decode(ciphertext.strip(" \r\n\t"),validate=True)
        if not raw or len(raw)%16:
            raise WifiError()
        d=Cipher(algorithms.AES(_key(token)),modes.CBC(_IV)).decryptor()
        data=d.update(raw)+d.finalize()
        try:
            unpad=padding.PKCS7(128).unpadder()
            plain=unpad.update(data)+unpad.finalize()
        except ValueError:
            # Only the precisely observed trailing NUL padding is accepted.
            # Do not silently strip other non-printable bytes.
            plain=data.rstrip(b"\0")
            if plain==data or len(data)-len(plain)>16:
                raise WifiError()
        if n not in (len(plain),len(data)):
            raise WifiError()
        value=plain.decode("utf-8","strict")
        if not _safe(value):raise WifiError()
        return value
    except (ValueError,UnicodeError,binascii.Error):
        raise WifiError() from None

def encrypt(value,token):
    """Encrypt changed password using firmware's exact AES-128-CBC protocol."""
    if not valid_password(value):raise WifiError()
    raw=value.encode("ascii")
    p=padding.PKCS7(128).padder()
    padded=p.update(raw)+p.finalize()
    e=Cipher(algorithms.AES(_key(token)),modes.CBC(_IV)).encryptor()
    return base64.b64encode(e.update(padded)+e.finalize()).decode("ascii")

def _radio(band,source):
    fields=_RADIO_FIELDS[band]
    if not isinstance(source,dict) or not fields<=source.keys():raise WifiError()
    r={k:source[k] for k in sorted(fields)}
    for k in _RADIO_INT:
        if type(r[k]) is not int:raise WifiError()
    for k in fields-_RADIO_INT-{"sideband"}:
        if type(r[k]) is not bool:raise WifiError()
    if band=="2g" and r["sideband"] not in ("-1","1"):raise WifiError()
    if r["id"]!=(1 if band=="2g" else 0):raise WifiError()
    return r

def _wlan(band,source,token):
    if not isinstance(source,dict):raise WifiError()
    source=dict(source)
    if source.get("ssid_id")==1 and source.get("status") is False and source.get("enc-method")=="none":
        # Precisely observed omitted fields of a disabled guest profile;
        # native GUI serializes these defaults. Never fill gaps for primary WLAN.
        source.setdefault("enc-key","")
        source.setdefault("enc-key-len","")
        source.setdefault("enc-algorithm","aes")
    if not _WLAN_SET<=source.keys():raise WifiError()
    w={k:source[k] for k in sorted(_WLAN_SET)}
    if any(type(w[k]) is not int for k in _WLAN_INT) or any(type(w[k]) is not bool for k in _WLAN_BOOL) or any(not _safe(w[k]) for k in _WLAN_STR-{"enc-key","r-key"}) or any(not isinstance(w[k],str) for k in ("enc-key","r-key")):
        raise WifiError()
    if w["id"]!=(1 if band=="2g" else 0) or w["ssid_id"] not in (0,1) or w["enc-method"] not in _SEEN_MODES:
        raise WifiError()
    decrypt(w["r-key"],w["r-key-len"],token)
    key=decrypt(w["enc-key"],w["enc-key-len"],token)
    if w["enc-method"] in ("PSK2","PSK") and not valid_password(key):
        # Even a disabled personal profile must have its actual key available
        # before a complete form can safely be re-submitted.
        raise WifiError()
    return w

class KaonWifiForm:
    def __init__(self,body,token):
        self.body=body
        self._token=token  # only during active local API call

    @classmethod
    def parse(cls,raw,token):
        if not isinstance(raw,dict) or type(raw.get("band-steering")) is not bool:
            raise WifiError()
        _key(token)
        body={"band-steering":raw["band-steering"]}
        for band in ("2g","5g"):
            source=raw.get(band)
            if not isinstance(source,dict) or not isinstance(source.get("wlans"),list) or len(source["wlans"])!=2:
                raise WifiError()
            radio=_radio(band,source.get("radio"))
            wlans=[_wlan(band,w,token) for w in source["wlans"]]
            if {w["ssid_id"] for w in wlans}!={0,1}:raise WifiError()
            body[band]={"radio":radio,"wlans":sorted(wlans,key=lambda w:w["ssid_id"])}
        return cls(body,token)

    def wlan(self,band):
        if type(band) is not int or band not in (0,1):raise WifiError()
        return self.body["2g" if band==0 else "5g"]["wlans"][0]

    def current_key(self,band):
        w=self.wlan(band)
        if w["enc-method"]!="PSK2" or w["enc-algorithm"].lower()!="aes":
            return None
        value=decrypt(w["enc-key"],w["enc-key-len"],self._token)
        return value if valid_password(value) else None

    def profile(self,band):
        return self.current_key(band) is not None

    def steering(self):
        return self.body["band-steering"]

    def security_options(self,band):
        # Only the actual verified WPA2 personal mode; never offer open,
        # enterprise or legacy/unverified modes.
        return ["PSK2"] if self.profile(band) else []

    def radio(self,band):
        return type(self.wlan(band)["status"]) is bool

    def change(self,band,field,wanted):
        wlan=self.wlan(band)
        if field=="radio":
            if type(wanted) is not bool:raise WifiError()
            if wlan["status"]==wanted:return False
            wlan["status"]=wanted
        elif field=="steering":
            if band!=0 or type(wanted) is not bool:raise WifiError()
            if self.steering()==wanted:
                if not wanted or all(self.wlan(i)["status"] for i in (0,1)):return False
            # Native GUI normalizes 2.4 GHz SSID when toggling steering.
            if wanted and (self.wlan(0)["enc-method"]!=self.wlan(1)["enc-method"]
                    or self.current_key(0) is None or self.current_key(0)!=self.current_key(1)):
                # The native GUI synchronizes SSID only. Require compatible
                # credentials/mode instead of silently merging unlike profiles.
                raise WifiError()
            v=self.wlan(1)["ssid"] if wanted else self.wlan(0)["ssid"]+"-2.4GHz"
            if not valid_ssid(v):raise WifiError()
            self.wlan(0)["ssid"]=v
            if wanted:
                for i in (0,1):self.wlan(i)["status"]=True
            self.body["band-steering"]=wanted
        elif field=="ssid":
            if not valid_ssid(wanted) or not self.profile(band):raise WifiError()
            if band==1 and self.steering():raise WifiError()
            affected=(0,1) if self.steering() else (band,)
            if all(self.wlan(i)["ssid"]==wanted for i in affected):return False
            for i in affected:self.wlan(i)["ssid"]=wanted
        elif field=="password":
            if not valid_password(wanted) or not self.profile(band):raise WifiError()
            if band==1 and self.steering():raise WifiError()
            affected=(0,1) if self.steering() else (band,)
            if any(not self.profile(i) for i in affected):raise WifiError()
            if all(self.current_key(i)==wanted for i in affected):return False
            for i in affected:
                w=self.wlan(i);w["enc-key"]=encrypt(wanted,self._token);w["enc-key-len"]=str(len(wanted.encode("ascii")))
        elif field=="security":
            if wanted not in self.security_options(band):raise WifiError()
            if self.wlan(band)["enc-method"]==wanted:return False
            raise WifiError()  # no unverified security-mode transition
        else:
            raise WifiError()
        return True

    def payload(self):
        # The exact preserved radio & WLAN schema; no bssid or GUI telemetry.
        out={"in-body":deepcopy(self.body)}
        # The observed native GUI re-encrypts the enabled personal WLAN
        # key with PKCS7 and submits the actual plaintext character count.
        # Preserve its plaintext exactly; GET may instead use NUL padding.
        for band in ("2g","5g"):
            for w in out["in-body"][band]["wlans"]:
                if w["status"] is True and w["enc-method"] in ("PSK2","PSK"):
                    key=decrypt(w["enc-key"],w["enc-key-len"],self._token)
                    if not valid_password(key):raise WifiError()
                    w["enc-key"]=encrypt(key,self._token)
                    w["enc-key-len"]=str(len(key))
        if not valid_payload(out,self._token):raise WifiError()
        return out

    def equivalent_settings(self,other):
        """Check that the modem kept both radios and all four WLAN settings."""
        if self.steering()!=other.steering():return False
        for band in ("2g","5g"):
            if self.body[band]["radio"]!=other.body[band]["radio"]:return False
            for expected,actual in zip(self.body[band]["wlans"],other.body[band]["wlans"]):
                for key in _WLAN_SET-{"enc-key","enc-key-len","r-key","r-key-len"}:
                    if expected[key]!=actual[key]:return False
                for field in ("enc-key","r-key"):
                    length=field+"-len"
                    if decrypt(expected[field],expected[length],self._token)!=decrypt(actual[field],actual[length],other._token):
                        return False
        return True

    def matches(self,band,field,wanted):
        if field=="steering":return self.steering() is wanted
        if field=="radio":return self.wlan(band)["status"] is wanted
        if field=="security":return self.wlan(band)["enc-method"]==wanted
        affected=(0,1) if self.steering() else (band,)
        if field=="ssid":return all(self.wlan(i)["ssid"]==wanted for i in affected)
        if field=="password":return all(self.current_key(i)==wanted for i in affected)
        return False

def valid_payload(value,token):
    if not isinstance(value,dict) or set(value)!={"in-body"} or not isinstance(value["in-body"],dict):
        return False
    source=value["in-body"]
    if set(source)!={"band-steering","2g","5g"}:return False
    try:
        parsed=KaonWifiForm.parse(source,token)
        for band in ("2g","5g"):
            if set(source[band])!={"radio","wlans"} or set(source[band]["radio"])!=_RADIO_FIELDS[band]:return False
            if any(set(w)!=_WLAN_SET for w in source[band]["wlans"]):return False
        return True
    except (WifiError,ValueError,TypeError):
        return False
