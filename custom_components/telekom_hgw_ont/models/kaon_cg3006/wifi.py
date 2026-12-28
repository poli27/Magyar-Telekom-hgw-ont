"""Exact native CryptoJS salted key encoding; no plaintext is persisted."""
from __future__ import annotations
import base64,hashlib,os,re
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes

SAFE_MODES=("psk2","sae","sae-mixed")
class WifiError(Exception):pass

def valid_key(value):
    return isinstance(value,str) and 8<=len(value)<=63 and value.strip() and not re.fullmatch(r"[*xX]+",value) and all(32<=ord(c)<=126 for c in value)

def valid_ssid(value):
    return isinstance(value,str) and bool(value.strip()) and len(value.encode("utf-8"))<=32 and all(32<=ord(c)!=127 for c in value)

def _derive(salt):
    if len(salt)!=8:raise WifiError("Invalid salt")
    out=b"";previous=b""
    while len(out)<48:
        previous=hashlib.md5(previous+b"kaon"+salt,usedforsecurity=False).digest()
        out+=previous
    return out[:32],out[32:48]

def encrypt_key(value):
    if not valid_key(value):raise WifiError("Invalid Wi-Fi key")
    salt=os.urandom(8);key,iv=_derive(salt)
    pad=padding.PKCS7(128).padder()
    padded=pad.update(value.encode("ascii"))+pad.finalize()
    crypt=Cipher(algorithms.AES(key),modes.CBC(iv)).encryptor()
    return base64.b64encode(b"Salted__"+salt+crypt.update(padded)+crypt.finalize()).decode("ascii")

def decrypt_key(value):
    if not isinstance(value,str) or len(value)>512:raise WifiError("Invalid encrypted Wi-Fi key")
    try:
        raw=base64.b64decode(value,validate=True)
        if not raw.startswith(b"Salted__") or len(raw)<32 or (len(raw)-16)%16:raise ValueError()
        key,iv=_derive(raw[8:16])
        decrypt=Cipher(algorithms.AES(key),modes.CBC(iv)).decryptor()
        data=decrypt.update(raw[16:])+decrypt.finalize()
        unpad=padding.PKCS7(128).unpadder()
        value=(unpad.update(data)+unpad.finalize()).decode("ascii")
        if not valid_key(value):raise ValueError()
        return value
    except (ValueError,TypeError,UnicodeError):
        raise WifiError("Unverified Wi-Fi passphrase") from None

def main_profile(raw,band):
    if band not in (0,1) or not isinstance(raw,dict):return None
    values=raw.get("values")
    row=values.get("default_radio"+str(band)) if isinstance(values,dict) else None
    if not isinstance(row,dict) or row.get(".type")!="wifi-iface" or row.get(".name")!="default_radio"+str(band) or row.get("device")!="radio"+str(band) or row.get("ifname")!="wl"+str(band):
        return None
    return row

def bridge_off(raw):
    return isinstance(raw,dict) and isinstance(raw.get("result"),dict) and isinstance(raw["result"].get("bridge"),dict) and raw["result"]["bridge"].get("status")=="off"
