"""Private LAN HTTP XMO client for the verified Telekom F@st 5670 ONT.

The firmware offers HTTP only. The public JS hash detects interface changes but is
not cryptographic authentication of the peer; users must approve trusted LAN use.
"""
from __future__ import annotations
from datetime import datetime, timezone
from hashlib import sha256, sha512
from hmac import compare_digest
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlencode
import ipaddress
import json
import re
import secrets
import threading
import time
from .clients import parse_clients
from .nat import NatError,parse_xmo,valid_rule,valid_dmz,overlap

PATH="/cgi/json-req"
PUBLIC="/2.0/gui/login/js/config-login.js"
INFO="Device/DeviceInfo/"
RADIOS=("Device/WiFi/Radios/Radio[Alias=\"RADIO2G4\"]/","Device/WiFi/Radios/Radio[Alias=\"RADIO5G\"]/")
SSIDS=("Device/WiFi/SSIDs/SSID[Alias=\"WL_PRIV\"]/","Device/WiFi/SSIDs/SSID[Alias=\"WL_VIDEO_5G\"]/")
APS=("Device/WiFi/AccessPoints/AccessPoint[Alias=\"PRIV0\"]/","Device/WiFi/AccessPoints/AccessPoint[Alias=\"VID1\"]/")
GUEST_SSIDS=('Device/WiFi/SSIDs/SSID[Alias="WL_GUEST"]/','Device/WiFi/SSIDs/SSID[Alias="WL_GUEST_5G"]/')
GUEST_APS=('Device/WiFi/AccessPoints/AccessPoint[Alias="GUEST1"]/','Device/WiFi/AccessPoints/AccessPoint[Alias="GUEST3"]/')
IP_GUEST='Device/IP/Interfaces/Interface[Alias="IP_BR_GUEST"]/'
STEERING="Device/WiFi/BandSteering/Enable"
MODE=INFO+"Mode"
CLIENTS="Device/Hosts/Hosts"
NAT="Device/NAT/PortMappings"
DMZ=NAT+'/PortMapping[Service="DMZ"]/'
OPTICAL="Device/Optical/Interfaces"
ETH="Device/Ethernet/Interfaces"
IP_LAN='Device/IP/Interfaces/Interface[Alias="IP_BR_LAN"]/'
IP_WAN='Device/IP/Interfaces/Interface[Alias="IP_DATA"]/'
PPP='Device/PPP/Interfaces/Interface[Alias="PPP_DATA"]/'
SAFE_SECURITY={"WPA2_PERSONAL","WPA2_WPA3_PERSONAL","WPA3_PERSONAL"}
SYSTEM_FIELDS={"hardware_version":"HardwareVersion","model_number":"ModelNumber","internal_firmware":"InternalFirmwareVersion","bootloader":"BootloaderVersion","mode":"Mode"}
SYSTEM_NUM={"uptime":"UpTime","reboot_count":"RebootCount","memory_total":"MemoryStatus/Total","memory_free":"MemoryStatus/Free","cpu_usage":"ProcessStatus/CPUUsage","load1":"LoadAverage/Load1","load5":"LoadAverage/Load5","load15":"LoadAverage/Load15"}
NETWORKS=tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
MAX_BODY=2_500_000

class Sagem5670Error(Exception): pass
class AuthenticationError(Sagem5670Error): pass
class FormUnavailable(Sagem5670Error): pass
class MutationUncertain(Sagem5670Error): pass

def private_ipv4(host):
    try:return any(ipaddress.IPv4Address(host) in n for n in NETWORKS)
    except (ValueError,TypeError):return False

def _http(host,method,path,body=None):
    if not private_ipv4(host) or path not in (PATH,PUBLIC):
        raise Sagem5670Error("Unverified private address or path")
    conn=HTTPConnection(host,80,timeout=12)
    headers={"Connection":"close","Accept":"application/json, text/javascript, */*; q=0.01",
             "X-Requested-With":"XMLHttpRequest","Origin":"http://"+host,
             "Referer":"http://"+host+"/2.0/gui/"}
    if body is not None:headers["Content-Type"]="application/x-www-form-urlencoded; charset=UTF-8"
    try:
        conn.request(method,path,body=body,headers=headers)
        r=conn.getresponse()
        if r.status!=200:raise Sagem5670Error("Unexpected modem response")
        raw=r.read(MAX_BODY+1)
        if len(raw)>MAX_BODY:raise Sagem5670Error("Response exceeds limit")
        return raw
    except (OSError,ValueError,HTTPException):
        raise Sagem5670Error("Modem HTTP error") from None
    finally:conn.close()

def discover_identity(host):
    raw=_http(host,"GET",PUBLIC)
    # This marker is only a protocol-family check; identity is verified after login.
    if b"LoginController" not in raw or b"anon.login" not in raw:
        raise Sagem5670Error("Unexpected Sagemcom login interface")
    return sha256(raw).hexdigest()

def _sha(s):return sha512(s.encode("utf-8")).hexdigest()

def _error(o):
    return str(o.get("error",{}).get("description","") or "") if isinstance(o,dict) and isinstance(o.get("error",{}),dict) else ""

def _action(method,path=None,params=None,index=0):
    a={"id":index,"method":method}
    if path is not None:a["xpath"]=path
    if params is not None:a["parameters"]=params
    if method=="getValue":a["options"]={}
    return a

def _bool(v):
    if isinstance(v,bool):return v
    if str(v).strip().lower() in ("1","true","enabled","on"):return True
    if str(v).strip().lower() in ("0","false","disabled","off"):return False
    return None

def _num(v):
    try:
        if isinstance(v,bool):return None
        if isinstance(v,int):return v if abs(v)<2**64 else None
        if isinstance(v,str) and re.fullmatch(r"-?\d{1,20}",v):
            n=int(v);return n if abs(n)<2**64 else None
        n=float(v)
        if not (-1e18<n<1e18):return None
        return int(n) if n.is_integer() else n
    except (ValueError,TypeError):return None

def _text(v):
    return v if isinstance(v,str) and 0<len(v)<=255 else None

def _put(out,key,val):
    if val is not None:out[key]=val

class Sagem5670Client:
    def __init__(self,host,user,password,identity,expected_id=None):
        if not private_ipv4(host) or not user or not password or not re.fullmatch(r"[a-f0-9]{64}",identity or ""):
            raise Sagem5670Error("Invalid local credentials or approved interface")
        self.host=host
        self.user=user
        self._password=password
        self.identity=identity
        self.expected_id=expected_id.lower() if expected_id else None
        self._lock=threading.RLock()
        self._session="0"
        self._nonce=""
        self._req=0
        self._pause_until=0.0
        self._reset_pending=False

    def _exchange(self,actions,priority=False,optional=False):
        if actions[0]["method"]!="logIn":time.sleep(0.35)
        cn=secrets.randbits(32)
        ha1=_sha(self.user+":"+self._nonce+":"+_sha(self._password))
        key=_sha(ha1+":"+str(self._req)+":"+str(cn)+":JSON:"+PATH)
        payload={"request":{"id":self._req,"session-id":self._session,"priority":priority,
                            "actions":actions,"cnonce":cn,"auth-key":key}}
        self._req+=1
        raw=_http(self.host,"POST",PATH,urlencode({"req":json.dumps(payload,separators=(",",":"))}).encode())
        try:
            root=json.loads(raw)
            reply=root["reply"]
            rows=reply.get("actions",[])
        except (ValueError,KeyError,TypeError,AttributeError):
            raise Sagem5670Error("Malformed XMO response") from None
        if not isinstance(rows,list) or not all(isinstance(row,dict) for row in rows):raise Sagem5670Error("Malformed XMO actions")
        errors=[_error(reply)]+[_error(a) for a in rows]
        if any(any(word in err for word in ("AUTH","LOGIN","SESSION","PASSWORD")) for err in errors):
            raise AuthenticationError("XMO authentication rejected")
        e=errors[0]
        if e not in ("","XMO_REQUEST_NO_ERR") and not(optional and e=="XMO_REQUEST_ACTION_ERR" and rows):
            raise Sagem5670Error("XMO request rejected")
        return rows

    def _login(self):
        if self._reset_pending or time.monotonic()<self._pause_until:
            raise Sagem5670Error("Device maintenance pending")
        if not compare_digest(discover_identity(self.host),self.identity):
            raise Sagem5670Error("Public login interface changed; reapprove connection")
        self._session="0";self._nonce="";self._req=0
        opts={"nss":[{"name":"gtw","uri":"http://sagemcom.com/gateway-data"}],
              "context-flags":{"get-content-name":True,"local-time":True},
              "capability-depth":2,"capability-flags":{"name":True,"default-value":False,"restriction":True,"description":False},
              "time-format":"ISO_8601","language":"ident"}
        rows=self._exchange([_action("logIn",params={"user":self.user,"persistent":"true","session-options":opts})],True)
        try:
            p=rows[0]["callbacks"][0]["parameters"]
            sid=p["id"];nonce=p["nonce"]
            if not isinstance(sid,(str,int)) or str(sid) in ("","0") or not isinstance(nonce,str) or not nonce:
                raise ValueError()
        except (KeyError,IndexError,TypeError,ValueError):
            raise AuthenticationError("Invalid session") from None
        self._session=sid;self._nonce=nonce

    def _logout(self):
        try:
            if str(self._session)!="0":self._exchange([_action("logOut")])
        except Sagem5670Error:pass
        finally:self._session="0";self._nonce="";self._req=0

    def _get(self,paths,optional=True):
        if len(paths)>12:
            out={}
            for i in range(0,len(paths),12):out.update(self._get(paths[i:i+12],optional))
            return out
        rows=self._exchange([_action("getValue",p,index=i) for i,p in enumerate(paths)],optional=optional)
        out={}
        for row in rows:
            if not isinstance(row,dict) or _error(row) not in ("","XMO_NO_ERR"):continue
            try:
                i=row["id"]
                if isinstance(i,str) and i.isdigit():i=int(i)
                if not isinstance(i,int) or not 0<=i<len(paths):continue
                value=row["callbacks"][0]["parameters"]["value"]
                if value is not None:out[paths[i]]=value
            except (KeyError,IndexError,TypeError):continue
        return out

    def _check_model(self):
        info=self._get([INFO+"ModelName",INFO+"SoftwareVersion",INFO+"Manufacturer",INFO+"SerialNumber"],False)
        model=info.get(INFO+"ModelName")
        firmware=info.get(INFO+"SoftwareVersion")
        vendor=info.get(INFO+"Manufacturer")
        serial=info.get(INFO+"SerialNumber")
        if model!="Fast5670AX" or not isinstance(firmware,str) or not firmware.startswith("SGFm") or vendor!="Sagemcom" or not isinstance(serial,str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,80}",serial):
            raise Sagem5670Error("Unverified F@st 5670 model")
        identifier=serial.lower()
        if self.expected_id is not None and not compare_digest(identifier,self.expected_id):
            raise Sagem5670Error("Modem serial does not match configured device")
        return {"model":model,"firmware":firmware,"vendor":vendor,"device_id":identifier}

    def _set(self,path,value):
        rows=self._exchange([_action("setValue",path,{"value":value})])
        if len(rows)!=1 or _error(rows[0])!="XMO_NO_ERR":
            raise MutationUncertain("No confirmed write response")
        return True

    def close(self):
        # Every operation uses a new session and logs out, never a secret token at rest.
        pass

    def poll(self):
        with self._lock:
            self._login()
            try:
                out=self._check_model()
                system=self._get([INFO+p for p in list(SYSTEM_FIELDS.values())+list(SYSTEM_NUM.values())])
                for k,p in SYSTEM_FIELDS.items():_put(out,k,_text(system.get(INFO+p)))
                for k,p in SYSTEM_NUM.items():_put(out,k,_num(system.get(INFO+p)))
                t=out.get("memory_total")
                f=out.get("memory_free")
                if isinstance(t,(int,float)) and isinstance(f,(int,float)) and t>0 and 0<=f<=t:
                    out["memory_usage"]=round((t-f)/t*100,2)
                paths=[OPTICAL,ETH,"Device/Optical/G988/GponState",IP_LAN+"Status",IP_WAN+"Status",
                       IP_LAN+"IPv4Addresses",IP_WAN+"IPv4Addresses",IP_LAN+"IPv6Addresses",IP_WAN+"IPv6Addresses",
                       IP_LAN+"IPv6Prefixes",IP_WAN+"IPv6Prefixes",PPP+"ConnectionStatus",PPP+"LastConnectionError",
                       PPP+"IPCP/LocalIPAddress",PPP+"IPCP/RemoteIPAddress",PPP+"IPCP/DNSServers"]
                raw=self._get(paths)
                _parse_optical(out,raw.get(OPTICAL))
                _put(out,"gpon_state",_text(raw.get("Device/Optical/G988/GponState")))
                _parse_interfaces(out,raw.get(ETH))
                for prefix,ip in (("lan",IP_LAN),("wan",IP_WAN)):
                    _put(out,prefix+"_status",_text(raw.get(ip+"Status")))
                    _parse_ip(out,prefix,raw.get(ip+"IPv4Addresses"),raw.get(ip+"IPv6Addresses"),raw.get(ip+"IPv6Prefixes"))
                for key,path in (("ppp_status","ConnectionStatus"),("ppp_error","LastConnectionError"),("ppp_local_ip","IPCP/LocalIPAddress"),("ppp_remote_ip","IPCP/RemoteIPAddress"),("ppp_dns","IPCP/DNSServers")):
                    _put(out,key,_text(raw.get(PPP+path)))
                out.update(self._wifi_state())
                out.update(self._guest_state())
                nat=self._get([NAT])
                parsed=parse_xmo(nat.get(NAT))
                if parsed is not None:
                    rules,dmz=parsed
                    out["port_forward_available"]=True
                    out["port_forward_rules"]=rules
                    out["port_forward_count"]=len(rules)
                    router=out.get("mode")=="GW" and bool(out.get("lan_ipv4")) and bool(out.get("lan_mask"))
                    out["port_forward_writable"]=router
                    if dmz is not None:
                        out["dmz_enabled"]=dmz["enabled"]
                        out["dmz_status"]="Bekapcsolva" if dmz["enabled"] else "Kikapcsolva"
                        out["dmz_destination"]=dmz["destination"] or "—"
                        out["dmz_writable"]=router
                try:
                    clients=parse_clients(self._get([CLIENTS]).get(CLIENTS))
                except AuthenticationError:raise
                except (Sagem5670Error,ValueError):
                    out["client_list_status"]="unavailable"
                else:
                    out["client_list_status"]="available"
                    out["connected_clients"]=clients
                    out["connected_clients_count"]=sum(row["online"] is True for row in clients)
                out["last_success"]=datetime.now(timezone.utc)
                return out
            finally:self._logout()

    def _wifi_state(self):
        paths=[MODE,STEERING]
        radio_fields=("Enable","Status","Channel","OperatingStandards","OperatingChannelBandwidth")
        ap_fields=("Enable","Status","SSIDReference","Security/ModeEnabled","Security/ModesSupported")
        for b in (0,1):
            paths.extend(RADIOS[b]+p for p in radio_fields)
            paths.extend(SSIDS[b]+p for p in ("SSID","LowerLayers"))
            paths.extend(APS[b]+p for p in ap_fields)
        raw=self._get(paths)
        router=raw.get(MODE)=="GW"
        steering=_bool(raw.get(STEERING))
        out={}
        _put(out,"wifi_24_steering_enabled",steering)
        _put(out,"wifi_24_steering",str(steering) if steering is not None else None)
        out["wifi_24_steering_writable"]=router and steering is not None
        for b,prefix in ((0,"wifi_24"),(1,"wifi_5")):
            radio=_bool(raw.get(RADIOS[b]+"Enable"))
            ssid=_text(raw.get(SSIDS[b]+"SSID"))
            mode=_text(raw.get(APS[b]+"Security/ModeEnabled"))
            caps=_security_options(raw.get(APS[b]+"Security/ModesSupported"))
            refs=(raw.get(SSIDS[b]+"LowerLayers")=="Device/WiFi/Radios/Radio["+("RADIO2G4" if b==0 else "RADIO5G")+"]"
                  and raw.get(APS[b]+"SSIDReference")=="Device/WiFi/SSIDs/SSID["+("WL_PRIV" if b==0 else "WL_VIDEO_5G")+"]")
            _put(out,prefix+"_radio_enabled",radio)
            _put(out,prefix+"_ssid",ssid)
            _put(out,prefix+"_security",mode)
            _put(out,prefix+"_security_value",mode)
            _put(out,prefix+"_channel",_num(raw.get(RADIOS[b]+"Channel")))
            _put(out,prefix+"_status",_text(raw.get(RADIOS[b]+"Status")))
            _put(out,prefix+"_ap_status",_text(raw.get(APS[b]+"Status")))
            _put(out,prefix+"_standard",_text(raw.get(RADIOS[b]+"OperatingStandards")))
            _put(out,prefix+"_bandwidth",_text(raw.get(RADIOS[b]+"OperatingChannelBandwidth")))
            out[prefix+"_radio_writable"]=router and refs and radio is not None
            # While steering is active don't guess firmware shared-profile behavior.
            out[prefix+"_profile_writable"]=router and refs and ssid is not None and mode in SAFE_SECURITY and steering is False
            out[prefix+"_security_options"]=caps if out[prefix+"_profile_writable"] else []
            out[prefix+"_password_writable"]=out[prefix+"_profile_writable"]
        return out

    def _guest_state(self,raw=None):
        paths=[MODE,IP_LAN+"IPv4Addresses",IP_GUEST+"IPv4Addresses"]
        for s,a in zip(GUEST_SSIDS,GUEST_APS):
            paths.extend(s+p for p in ("SSID","Enable","Status","LowerLayers"))
            paths.extend(a+p for p in ("Enable","Status","SSIDReference","Security/ModeEnabled","Security/ModesSupported"))
        if raw is None:raw=self._get(paths)
        out={}
        router=raw.get(MODE)=="GW"
        def subnet(path):
            rows=[r for r in _rows(raw.get(path),"IPv4Address") if private_ipv4(r.get("IPAddress")) and isinstance(r.get("SubnetMask"),str)]
            if len(rows)!=1:return None
            try:return ipaddress.IPv4Network((rows[0]["IPAddress"],rows[0]["SubnetMask"]),strict=False)
            except ValueError:return None
        mainnet=subnet(IP_LAN+"IPv4Addresses");guestnet=subnet(IP_GUEST+"IPv4Addresses")
        dedicated=mainnet is not None and guestnet is not None and not mainnet.overlaps(guestnet)
        for b,prefix in ((0,"wifi_24_guest"),(1,"wifi_5_guest")):
            s=GUEST_SSIDS[b];a=GUEST_APS[b]
            ap=_bool(raw.get(a+"Enable"));ssid_on=_bool(raw.get(s+"Enable"))
            name=_text(raw.get(s+"SSID"));mode=_text(raw.get(a+"Security/ModeEnabled"))
            refs=(raw.get(s+"LowerLayers")=="Device/WiFi/Radios/Radio["+("RADIO2G4" if b==0 else "RADIO5G")+"]"
                  and raw.get(a+"SSIDReference")=="Device/WiFi/SSIDs/SSID["+("WL_GUEST" if b==0 else "WL_GUEST_5G")+"]")
            _put(out,prefix+"_ssid",name)
            _put(out,prefix+"_security",mode)
            _put(out,prefix+"_security_value",mode)
            _put(out,prefix+"_status",_text(raw.get(a+"Status")))
            _put(out,prefix+"_ssid_status",_text(raw.get(s+"Status")))
            _put(out,prefix+"_enabled",ap and ssid_on if ap is not None and ssid_on is not None else None)
            _put(out,prefix+"_radio_enabled",ap and ssid_on if ap is not None and ssid_on is not None else None)
            _put(out,prefix+"_subnet",str(guestnet) if dedicated else None)
            safe=router and dedicated and refs and ap is not None and ssid_on is not None and name is not None and mode=="WPA2_PERSONAL"
            out[prefix+"_radio_writable"]=safe
            out[prefix+"_profile_writable"]=safe
            out[prefix+"_password_writable"]=safe
            out[prefix+"_security_options"]=[]  # Only unchanged WPA2 credential was verified; mode is read-only.
        return out

    def change_guest_wifi(self,band,field,wanted):
        if type(band) is not int or band not in (0,1):raise FormUnavailable("Invalid guest Wi-Fi band")
        pref=("wifi_24_guest","wifi_5_guest")[band];s=GUEST_SSIDS[band];a=GUEST_APS[band]
        with self._lock:
            self._login()
            try:
                self._check_model()
                state=self._guest_state()
                if state.get(pref+"_profile_writable") is not True:raise FormUnavailable("Verified separate WPA2 guest network required")
                if field=="radio" and type(wanted) is bool:
                    values={a+"Enable":wanted,s+"Enable":wanted}
                elif field=="ssid" and isinstance(wanted,str) and wanted.strip() and len(wanted.encode("utf-8"))<=32 and all(32<=ord(c)!=127 for c in wanted):
                    values={s+"SSID":wanted}
                elif field=="password" and _valid_key(wanted):
                    values={a+"Security/KeyPassphrase":wanted}
                else:raise FormUnavailable("Unsupported guest setting")
                try:
                    if field=="radio":
                        rows=self._exchange([_action("setValue",p,{"value":v},index=i) for i,(p,v) in enumerate(values.items())])
                        if len(rows)!=2 or any(_error(r)!="XMO_NO_ERR" for r in rows):raise MutationUncertain("No confirmed guest AP/SSID acknowledgement")
                    else:
                        for p,v in values.items():self._set(p,v)
                    time.sleep(0.5)
                    actual=self._get(list(values),False)
                    for p,v in values.items():
                        back=actual.get(p)
                        if type(v) is bool:back=_bool(back)
                        if back!=v:raise MutationUncertain("Guest Wi-Fi readback differs")
                    if self._guest_state().get(pref+"_profile_writable") is not True:raise MutationUncertain("Guest network verification lost")
                    return True
                except Sagem5670Error:raise MutationUncertain("Guest Wi-Fi outcome uncertain; inspect modem and do not retry") from None
            finally:self._logout()

    def change_wifi(self,band,field,wanted):
        if isinstance(field,str) and field.startswith("guest_"):return self.change_guest_wifi(band,field.removeprefix("guest_"),wanted)
        if band not in (0,1):raise FormUnavailable("Invalid Wi-Fi band")
        pref="wifi_24" if band==0 else "wifi_5"
        with self._lock:
            self._login()
            try:
                self._check_model()
                state=self._wifi_state()
                if field=="radio" and state.get(pref+"_radio_writable") is True and isinstance(wanted,bool):
                    path=RADIOS[band]+"Enable";old=state.get(pref+"_radio_enabled")
                elif field=="steering" and band==0 and state.get(pref+"_steering_writable") is True and isinstance(wanted,bool):
                    path=STEERING;old=state.get(pref+"_steering_enabled")
                elif state.get(pref+"_profile_writable") is True and field in ("ssid","password","security"):
                    if field=="ssid" and isinstance(wanted,str) and wanted.strip() and len(wanted.encode("utf-8"))<=32 and all(ord(c)>=32 and ord(c)!=127 for c in wanted):
                        path=SSIDS[band]+"SSID";old=state.get(pref+"_ssid")
                    elif field in ("password","security"):
                        return self._change_security(band,field,wanted,state,pref)
                    else:raise FormUnavailable("Unsupported Wi-Fi value")
                else:raise FormUnavailable("Wi-Fi form or mode not verified")
                if old==wanted:return True
                try:
                    self._set(path,wanted)
                    time.sleep(0.5)
                    actual=self._get([path],False).get(path)
                    if isinstance(wanted,bool):actual=_bool(actual)
                    if actual!=wanted:raise MutationUncertain("No verified readback")
                except Sagem5670Error:
                    raise MutationUncertain("Write outcome uncertain") from None
                return True
            finally:self._logout()

    def _change_security(self,band,field,wanted,state,pref):
        """Keep the live active credential across security transitions, never expose it."""
        base=APS[band]+"Security/"
        mode_path=base+"ModeEnabled"
        key_path=base+"KeyPassphrase"
        sae_path=base+"SAEPassphrase"
        current=state.get(pref+"_security_value")
        mode=wanted if field=="security" else current
        if mode not in SAFE_SECURITY or current not in SAFE_SECURITY:
            raise FormUnavailable("Unverified security")
        if field=="security":
            if mode not in state.get(pref+"_security_options",[]):raise FormUnavailable("Unverified mode")
            if current==mode:return True
            active=sae_path if "WPA3" in current else key_path
            key=self._get([active],False).get(active)
            if not _valid_key(key):raise FormUnavailable("Active credential unavailable; set a valid password first")
        else:
            key=wanted
            if not _valid_key(key):raise FormUnavailable("Invalid Wi-Fi password")
        # Native UI applies the mode first, then writes its applicable
        # credential. Mixed mode needs both passphrase fields identical.
        writes=[]
        if field=="security":writes.append((mode_path,mode))
        if mode in ("WPA2_PERSONAL","WPA2_WPA3_PERSONAL"):writes.append((key_path,key))
        if mode in ("WPA3_PERSONAL","WPA2_WPA3_PERSONAL"):writes.append((sae_path,key))
        try:
            for path,val in writes:self._set(path,val)
            time.sleep(0.5)
            verify=dict(writes);verify[mode_path]=mode
            actual=self._get(list(verify),False)
            if any(actual.get(path)!=val for path,val in verify.items()):
                raise MutationUncertain("No verified credential or mode readback")
        except Sagem5670Error:
            raise MutationUncertain("Security save outcome uncertain") from None
        return True

    def _fresh_nat(self):
        self._check_model()
        raw=self._get([MODE,IP_LAN+"IPv4Addresses",NAT],False)
        if raw.get(MODE)!="GW":raise FormUnavailable("Verified router mode required")
        lans=_rows(raw.get(IP_LAN+"IPv4Addresses"),"IPv4Address")
        valid=[x for x in lans if x.get("Alias")=="IP_BR_LAN_ADDRESS" and x.get("Status")=="ENABLED" and private_ipv4(x.get("IPAddress")) and isinstance(x.get("SubnetMask"),str)]
        if len(valid)!=1:raise FormUnavailable("Verified LAN subnet required")
        parsed=parse_xmo(raw.get(NAT))
        if parsed is None:raise FormUnavailable("Unverified NAT table")
        return valid[0]["IPAddress"],valid[0]["SubnetMask"],parsed

    def _nat_readback(self):
        parsed=parse_xmo(self._get([NAT],False).get(NAT))
        if parsed is None:raise MutationUncertain("No verified NAT table readback")
        return parsed

    @staticmethod
    def _nat_uid(uid):
        if not isinstance(uid,str) or not re.fullmatch(r"[1-9][0-9]{0,5}",uid) or uid=="1":raise FormUnavailable("Unverified user rule UID")
        return NAT+'/PortMapping[@uid='+uid+']'

    def change_port_forward(self,action,rule):
        if action not in ("add","delete") or not isinstance(rule,dict):raise FormUnavailable("Invalid forwarding operation")
        with self._lock:
            self._login()
            try:
                ip,mask,(before,dmz)=self._fresh_nat()
                old={r["id"]:r for r in before}
                if action=="add":
                    try:
                        wanted=valid_rule(rule,ip,mask)
                        if wanted["protocol"]!="TCP":raise NatError("Only verified TCP creation")
                        if overlap(before,wanted):raise NatError("Conflicting forwarding rule")
                    except NatError:raise FormUnavailable("Invalid or conflicting rule") from None
                    aliases={r.get("alias") for r in before}
                    alias=next(("PORTFW_RULE_"+str(i) for i in range(1,257) if "PORTFW_RULE_"+str(i) not in aliases),None)
                    if alias is None:raise FormUnavailable("No free forwarding alias")
                    params={"Enable":False,"Service":"NONE","Protocol":wanted["protocol"],"Description":wanted["description"],"RemoteHost":"","InternalClient":wanted["internal_client"],
                            "ExternalPortEndRange":wanted["external_port"],"InternalPort":wanted["internal_port"],"ExternalPort":wanted["external_port"],"Alias":alias}
                    try:
                        rows=self._exchange([_action("addChild",NAT,{"value":{"PortMapping":params}})])
                        if len(rows)!=1 or _error(rows[0])!="XMO_NO_ERR":raise MutationUncertain("No confirmed rule creation")
                        after,after_dmz=self._nat_readback()
                        new={r["id"]:r for r in after}
                        extra=set(new)-set(old)
                        if len(extra)!=1 or any(new.get(k)!=v for k,v in old.items()) or dmz!=after_dmz:raise MutationUncertain("NAT table changed unexpectedly")
                        uid=next(iter(extra));created=new[uid]
                        if (created.get("origin")!="Static" or created.get("alias")!=alias or created.get("enabled") is not False
                            or any(created.get(k)!=v for k,v in wanted.items()) or created.get("external_end")!=wanted["external_port"]):raise MutationUncertain("Created rule differs")
                        path=self._nat_uid(uid)
                        self._set(path+"/Enable",True)
                        final,final_dmz=self._nat_readback();final={r["id"]:r for r in final}
                        expected={**new,uid:{**created,"enabled":True}}
                        if final!=expected or final_dmz!=dmz:raise MutationUncertain("Forwarding enable readback differs")
                        return True
                    except Sagem5670Error:raise MutationUncertain("Forwarding save outcome uncertain; inspect table; no retry") from None
                uid=rule.get("id");current=old.get(uid)
                if current is None or current!=rule or current.get("origin")!="Static":raise FormUnavailable("User rule changed or not deletable")
                path=self._nat_uid(uid)
                try:
                    rows=self._exchange([_action("deleteChild",path)])
                    if len(rows)!=1 or _error(rows[0])!="XMO_NO_ERR":raise MutationUncertain("No confirmed rule deletion")
                    final,final_dmz=self._nat_readback()
                    if {r["id"]:r for r in final}!={k:v for k,v in old.items() if k!=uid} or final_dmz!=dmz:raise MutationUncertain("Rule deletion readback differs")
                    return True
                except Sagem5670Error:raise MutationUncertain("Forwarding deletion uncertain; inspect table; no retry") from None
            finally:self._logout()

    def change_dmz(self,data,confirmed):
        if confirmed is not True:raise FormUnavailable("DMZ confirmation required")
        with self._lock:
            self._login()
            try:
                ip,mask,(before,dmz)=self._fresh_nat()
                if dmz is None:raise FormUnavailable("Verified hidden DMZ row unavailable")
                try:wanted=valid_dmz(data,ip,mask)
                except NatError:raise FormUnavailable("Invalid DMZ destination") from None
                if dmz["enabled"]==wanted["enabled"] and dmz["destination"]==wanted["destination"]:return True
                try:
                    # Disable before changing the exposed target, verify each stage.
                    if dmz["enabled"]:
                        self._set(DMZ+"Enable",False)
                        back,check=self._nat_readback()
                        if back!=before or check!={**dmz,"enabled":False}:raise MutationUncertain("DMZ disable unverified")
                        dmz=check
                    if dmz["destination"]!=wanted["destination"]:
                        self._set(DMZ+"InternalClient",wanted["destination"])
                        back,check=self._nat_readback()
                        if back!=before or check!={**dmz,"destination":wanted["destination"]}:raise MutationUncertain("DMZ target unverified")
                        dmz=check
                    if wanted["enabled"]:
                        self._set(DMZ+"Enable",True)
                        back,check=self._nat_readback()
                        if back!=before or check!={**dmz,"enabled":True}:raise MutationUncertain("DMZ enable unverified")
                    return True
                except Sagem5670Error:raise MutationUncertain("DMZ outcome uncertain; inspect modem and do not retry") from None
            finally:self._logout()

    def system_action(self,action,confirmed):
        if not confirmed or action not in MAINTENANCE:
            raise FormUnavailable("Explicit confirmation required")
        with self._lock:
            self._login()
            submitted=False
            try:
                self._check_model()
                # Exact operation added only after firmware verification.
                method,params=MAINTENANCE[action]
                submitted=True
                if action=="system_reset":self._reset_pending=True
                self._pause_until=time.monotonic()+180
                try:
                    rows=self._exchange([_action(method,"Device",params)])
                    return "accepted" if len(rows)==1 and _error(rows[0])=="XMO_NO_ERR" else "uncertain"
                except Sagem5670Error:return "uncertain"
            finally:
                if not submitted:self._logout()
                else:self._session="0";self._nonce="";self._req=0

def _valid_key(value):
    return isinstance(value,str) and 8<=len(value)<=63 and value.strip() and all(32<=ord(c)<=126 for c in value) and not re.fullmatch(r"[*xX]+",value)

def _security_options(raw):
    if isinstance(raw,str):raw=re.split(r"[,;|]",raw)
    if not isinstance(raw,list):return []
    out=[]
    for item in raw:
        if not isinstance(item,str):continue
        value=item.strip().upper().replace("-","_").replace(" ","_")
        if value in SAFE_SECURITY and value not in out:out.append(value)
    return out

def _rows(raw,label):
    if isinstance(raw,dict):raw=raw.get(label,[])
    if not isinstance(raw,list):return []
    return [r.get(label,r) for r in raw if isinstance(r,dict) and isinstance(r.get(label,r),dict)]

def _parse_optical(out,raw):
    for row in _rows(raw,"OpticalInterface"):
        if row.get("Alias")!="OPTICAL0":continue
        for k,p in (("pon_status","Status"),("optical_alarm","Alarm"),("optical_vendor","OpticalVendorName"),("optical_part","OpticalPartNumber")):
            _put(out,k,_text(row.get(p)))
        level=_num(row.get("OpticalSignalLevel"))
        tx=_num(row.get("TransmitOpticalLevel"))
        if row.get("Status") not in ("DORMANT","DOWN"):
            if level is not None and -100000<level<30000:out["rx_power"]=level/1000
            if tx is not None and -100000<tx<30000:out["tx_power"]=tx/1000
        temp=_num(row.get("Temperature"));v=_num(row.get("Voltage"));bias=_num(row.get("BIASCurrent"))
        if temp is not None and -40000<=temp<=120000:out["temperature"]=temp/1000
        if v is not None and 0<v<10000000:out["voltage"]=v/1000000
        if bias is not None and 0<=bias<1000000:out["bias_current"]=bias/1000
        _parse_stats(out,"optical",row.get("Stats"))

def _parse_stats(out,prefix,stats):
    if not isinstance(stats,dict):return
    for side,field in (("rx","Received"),("tx","Sent")):
        for unit in ("Bytes","Packets","Errors"):
            v=_num(stats.get(unit+field))
            if v is not None and v>=0:_put(out,prefix+"_"+side+"_"+unit.lower(),v)

def _parse_interfaces(out,raw):
    for row in _rows(raw,"Interface"):
        m=re.fullmatch(r"PHY([1-5])",str(row.get("Alias","")))
        if not m:continue
        prefix="eth"+m.group(1)
        _put(out,prefix+"_status",_text(row.get("Status")))
        _put(out,prefix+"_speed",_num(row.get("CurrentBitRate")))
        _put(out,prefix+"_duplex",_text(row.get("DuplexMode")))
        _parse_stats(out,prefix,row.get("Stats"))

def _ip_string(v):
    try:
        addr=ipaddress.ip_address(v)
        return str(addr) if not addr.is_unspecified else None
    except (ValueError,TypeError):return None

def _parse_ip(out,prefix,v4,v6,prefixes):
    for row in _rows(v4,"IPv4Address"):
        address=_ip_string(row.get("IPAddress"))
        if address:
            _put(out,prefix+"_ipv4",address)
            _put(out,prefix+"_mask",_text(row.get("SubnetMask")))
            _put(out,prefix+"_gateway",_ip_string(row.get("IPGateway")))
            _put(out,prefix+"_dns",_text(row.get("Dns")))
            break
    for row in _rows(v6,"IPv6Address"):
        addr=_ip_string(row.get("IPAddress"))
        if addr:
            _put(out,prefix+"_ipv6",addr);break
    for row in _rows(prefixes,"IPv6Prefix"):
        p=_text(row.get("Prefix"))
        if p and p!="::/0":_put(out,prefix+"_ipv6_prefix",p);break

MAINTENANCE={"system_reboot":("reboot",{"source":"GUI"}),"system_reset":("reinitialize",{"RestoreMode":"FACTORY"})}
