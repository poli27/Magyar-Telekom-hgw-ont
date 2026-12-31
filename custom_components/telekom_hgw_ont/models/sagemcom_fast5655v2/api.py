"""Private LAN HTTP XMO client for the verified Telekom F@st 5655v2 ONT.

The firmware offers HTTP only. The public JS hash detects interface changes but is
not cryptographic authentication of the peer; users must approve trusted LAN use.
"""
from __future__ import annotations
from datetime import datetime, timezone
from hashlib import sha256, md5
from hmac import compare_digest
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlencode
import ipaddress
import json
import re
import secrets
import threading
import time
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
MODE="Device/Managers/Network/Mode"
WAN_PROVISIONING="Device/Managers/Network/WanProvisioningMode"
NAT_IF="Device/NAT/InterfaceSettings"
DHCP_ENABLE="Device/DHCPv4/Server/Enable"
BRIDGE_ENABLE='Device/Bridging/Bridges/Bridge[Alias="BR_LAN"]/Ports/Port[Alias="VLAN_DATA"]/Enable'
ROUTER_ENABLE='Device/Routing/Routers/Router[Alias="DEFAULT_ROUTER"]/Enable'
WAN_LOWER='Device/IP/Interfaces/Interface[Alias="IP_DATA"]/LowerLayers'
PPP_ENABLE='Device/PPP/Interfaces/Interface[Alias="PPP_DATA"]/Enable'
VLAN_DATA="Device/Ethernet/VLANTerminations/VLANTermination[VLAN_DATA]"
PPP_DATA="Device/PPP/Interfaces/Interface[PPP_DATA]"
BRIDGE_LOWER=BRIDGE_ENABLE.removesuffix("Enable")+"LowerLayers"
ROUTER_DEFAULT=ROUTER_ENABLE.removesuffix("Enable")+"DefaultRouter"
ROUTER_STATUS=ROUTER_ENABLE.removesuffix("Enable")+"Status"
WAN_ENABLE=WAN_LOWER.removesuffix("LowerLayers")+"Enable"
PPP_LOWER=PPP_ENABLE.removesuffix("Enable")+"LowerLayers"
IP_DATA="Device/IP/Interfaces/Interface[IP_DATA]"
NAT="Device/NAT/PortMappings"
DMZ=NAT+'/PortMapping[Service="DMZ"]/'
OPTICAL="Device/Optical/Interfaces"
ETH="Device/Ethernet/Interfaces"
IP_LAN='Device/IP/Interfaces/Interface[Alias="IP_BR_LAN"]/'
IP_WAN='Device/IP/Interfaces/Interface[Alias="IP_DATA"]/'
PPP='Device/PPP/Interfaces/Interface[Alias="PPP_DATA"]/'
SAFE_SECURITY={"WPA2_PERSONAL","WPA2_WPA3_PERSONAL","WPA3_PERSONAL","WPA_WPA2_PERSONAL"}
VERIFIED_MAIN_SECURITY={"WPA2_PERSONAL","WPA_WPA2_PERSONAL"}
VERIFIED_ACTIVE_STEERING_BANDS={0,1}
VERIFIED_WRITES=frozenset({"nat","dmz","guest_ssid","guest_password","guest_radio","radio","steering","ssid","password","security"})
SYSTEM_FIELDS={"hardware_version":"HardwareVersion","model_number":"ModelNumber","internal_firmware":"InternalFirmwareVersion","bootloader":"BootloaderVersion"}
SYSTEM_NUM={"uptime":"UpTime","reboot_count":"RebootCount","memory_total":"MemoryStatus/Total","memory_free":"MemoryStatus/Free","cpu_usage":"ProcessStatus/CPUUsage","load1":"LoadAverage/Load1","load5":"LoadAverage/Load5","load15":"LoadAverage/Load15"}
NETWORKS=tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
MAX_BODY=2_500_000

class Sagem5655v2Error(Exception): pass
class AuthenticationError(Sagem5655v2Error): pass
class FormUnavailable(Sagem5655v2Error): pass
class MutationUncertain(Sagem5655v2Error): pass

def private_ipv4(host):
    try:return any(ipaddress.IPv4Address(host) in n for n in NETWORKS)
    except (ValueError,TypeError):return False

def _http(host,method,path,body=None):
    if not private_ipv4(host) or path not in (PATH,PUBLIC):
        raise Sagem5655v2Error("Unverified private address or path")
    conn=HTTPConnection(host,80,timeout=35)
    headers={"Connection":"close","Accept":"application/json, text/javascript, */*; q=0.01",
             "X-Requested-With":"XMLHttpRequest","Origin":"http://"+host,
             "Referer":"http://"+host+"/2.0/gui/"}
    if body is not None:headers["Content-Type"]="application/x-www-form-urlencoded; charset=UTF-8"
    try:
        conn.request(method,path,body=body,headers=headers)
        r=conn.getresponse()
        if r.status!=200:raise Sagem5655v2Error("Unexpected modem response")
        raw=r.read(MAX_BODY+1)
        if len(raw)>MAX_BODY:raise Sagem5655v2Error("Response exceeds limit")
        return raw
    except (OSError,ValueError,HTTPException):
        raise Sagem5655v2Error("Modem HTTP error") from None
    finally:conn.close()

def discover_identity(host):
    raw=_http(host,"GET",PUBLIC)
    # This marker is only a protocol-family check; identity is verified after login.
    if b"LoginController" not in raw or b"anon.login" not in raw or b"F@st 5655v2" not in raw:
        raise Sagem5655v2Error("Unexpected Sagemcom login interface")
    return sha256(raw).hexdigest()

def _sha(s):return md5(s.encode("utf-8"),usedforsecurity=False).hexdigest()

def _error(o):
    if not isinstance(o,dict) or not isinstance(o.get("error"),dict):return "UNKNOWN"
    e=o["error"]; code=e.get("code")
    if type(code) is int or isinstance(code,str) and code.isdigit():
        return {16777216:"XMO_REQUEST_NO_ERR",16777238:"XMO_NO_ERR",16777236:"XMO_REQUEST_ACTION_ERR",16777223:"XMO_AUTHENTICATION_ERR",16777225:"SESSION_LIMIT"}.get(int(code),"UNKNOWN")
    return "UNKNOWN"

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

class Sagem5655v2Client:
    def __init__(self,host,user,password,identity,expected_id=None,expected_mac=None):
        if not private_ipv4(host) or not user or not password or not re.fullmatch(r"[a-f0-9]{64}",identity or ""):
            raise Sagem5655v2Error("Invalid local credentials or approved interface")
        self.host=host
        self.user=user
        self._password=password
        self.identity=identity
        self.expected_id=expected_id.lower() if expected_id else None
        self.expected_mac=expected_mac.lower() if expected_mac else None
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
            raise Sagem5655v2Error("Malformed XMO response") from None
        if not isinstance(rows,list) or not all(isinstance(row,dict) for row in rows):raise Sagem5655v2Error("Malformed XMO actions")
        errors=[_error(reply)]+[_error(a) for a in rows]
        if "SESSION_LIMIT" in errors:raise Sagem5655v2Error("Modem session limit reached; wait before retry")
        if "XMO_AUTHENTICATION_ERR" in errors:raise AuthenticationError("XMO authentication rejected")
        e=errors[0]
        if e!="XMO_REQUEST_NO_ERR" and not(optional and e=="XMO_REQUEST_ACTION_ERR" and rows):
            raise Sagem5655v2Error("XMO request rejected")
        return rows

    def _login(self):
        if self._reset_pending or time.monotonic()<self._pause_until:
            raise Sagem5655v2Error("Device maintenance pending")
        if not compare_digest(discover_identity(self.host),self.identity):
            raise Sagem5655v2Error("Public login interface changed; reapprove connection")
        self._session="0";self._nonce="";self._req=0
        opts={"nss":[{"name":"gtw","uri":"http://sagemcom.com/gateway-data"}],
              "context-flags":{"get-content-name":True,"local-time":True},
              "capability-depth":2,"capability-flags":{"name":True,"default-value":False,"restriction":True,"description":False},
              "time-format":"ISO_8601","language":"ident"}
        rows=self._exchange([_action("logIn",params={"user":self.user,"persistent":"true","session-options":opts})],True)
        try:
            if len(rows)!=1 or _error(rows[0])!="XMO_NO_ERR":raise ValueError()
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
        except Sagem5655v2Error:pass
        finally:self._session="0";self._nonce="";self._req=0

    def _get(self,paths,optional=True):
        if len(paths)>12:
            out={}
            for i in range(0,len(paths),12):out.update(self._get(paths[i:i+12],optional))
            return out
        rows=self._exchange([_action("getValue",p,index=i) for i,p in enumerate(paths)],optional=optional)
        out={}
        for row in rows:
            if not isinstance(row,dict) or _error(row)!="XMO_NO_ERR":continue
            try:
                i=row["id"]
                if isinstance(i,str) and i.isdigit():i=int(i)
                if not isinstance(i,int) or not 0<=i<len(paths):continue
                value=row["callbacks"][0]["parameters"]["value"]
                if value is not None:out[paths[i]]=value
            except (KeyError,IndexError,TypeError):continue
        return out

    def _check_model(self):
        info=self._get([INFO+"ModelName",INFO+"ProductClass",INFO+"SoftwareVersion",INFO+"Manufacturer",INFO+"SerialNumber",INFO+"MACAddress"],False)
        model=info.get(INFO+"ModelName")
        firmware=info.get(INFO+"SoftwareVersion")
        vendor=info.get(INFO+"Manufacturer")
        serial=info.get(INFO+"SerialNumber")
        if model!="Fast5655v2AC" or info.get(INFO+"ProductClass")!="Fast5655" or not isinstance(serial,str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,80}",serial):
            raise Sagem5655v2Error("Unverified F@st 5655v2 model")
        raw_mac=info.get(INFO+"MACAddress")
        mac=raw_mac.replace(":","").replace("-","").lower() if isinstance(raw_mac,str) else ""
        if not re.fullmatch("[a-f0-9]{12}",mac) or mac in ("0"*12,"f"*12):raise Sagem5655v2Error("Device MAC identity unavailable")
        if self.expected_mac is not None and not compare_digest(self.expected_mac,mac):raise Sagem5655v2Error("Modem MAC does not match configured device")
        identifier=serial.lower()
        if self.expected_id is not None and not compare_digest(identifier,self.expected_id):
            raise Sagem5655v2Error("Modem serial does not match configured device")
        return {"model":model,"model_number":"Fast5655","firmware":_text(firmware),"vendor":_text(vendor) or "Sagemcom","device_id":identifier,"device_mac":mac}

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
                paths=[OPTICAL,ETH,"Device/Optical/G988/GponState",MODE,WAN_PROVISIONING,IP_LAN+"Status",IP_WAN+"Status",
                       IP_LAN+"IPv4Addresses",IP_WAN+"IPv4Addresses",IP_LAN+"IPv6Addresses",IP_WAN+"IPv6Addresses",
                       IP_LAN+"IPv6Prefixes",IP_WAN+"IPv6Prefixes",PPP+"ConnectionStatus",PPP+"LastConnectionError",
                       PPP+"IPCP/LocalIPAddress",PPP+"IPCP/RemoteIPAddress",PPP+"IPCP/DNSServers"]
                raw=self._get(paths)
                _parse_optical(out,raw.get(OPTICAL))
                _put(out,"gpon_state",_text(raw.get("Device/Optical/G988/GponState")))
                _put(out,"mode",_text(raw.get(MODE)))
                _put(out,"wan_provisioning",_text(raw.get(WAN_PROVISIONING)))
                _parse_interfaces(out,raw.get(ETH))
                for prefix,ip in (("lan",IP_LAN),("wan",IP_WAN)):
                    _put(out,prefix+"_status",_text(raw.get(ip+"Status")))
                    _parse_ip(out,prefix,raw.get(ip+"IPv4Addresses"),raw.get(ip+"IPv6Addresses"),raw.get(ip+"IPv6Prefixes"))
                for key,path in (("ppp_status","ConnectionStatus"),("ppp_error","LastConnectionError"),("ppp_local_ip","IPCP/LocalIPAddress"),("ppp_remote_ip","IPCP/RemoteIPAddress"),("ppp_dns","IPCP/DNSServers")):
                    _put(out,key,_text(raw.get(PPP+path)))
                router=self._router_mode()
                out["routed_verified"]=router
                if router and not out.get("mode"):out["mode"]="ROUTED (verified topology)"
                out.update(self._wifi_state(router=router))
                out.update(self._guest_state(router=router))
                nat=self._get([NAT])
                parsed=parse_xmo(nat.get(NAT))
                if parsed is not None:
                    rules,dmz=parsed
                    out["port_forward_available"]=True
                    out["port_forward_rules"]=rules
                    out["port_forward_count"]=len(rules)
                    router=router and bool(out.get("lan_ipv4")) and bool(out.get("lan_mask"))
                    out["port_forward_writable"]=router and "nat" in VERIFIED_WRITES
                    if dmz is not None:
                        out["dmz_enabled"]=dmz["enabled"]
                        out["dmz_status"]="Bekapcsolva" if dmz["enabled"] else "Kikapcsolva"
                        out["dmz_destination"]=dmz["destination"] or "—"
                        out["dmz_writable"]=router and "dmz" in VERIFIED_WRITES
                out["last_success"]=datetime.now(timezone.utc)
                return out
            finally:self._logout()

    def _router_mode(self):
        paths=[MODE,NAT_IF,DHCP_ENABLE,IP_LAN+"IPv4Addresses",BRIDGE_ENABLE,ROUTER_ENABLE,WAN_LOWER,PPP_ENABLE,BRIDGE_LOWER,ROUTER_DEFAULT,ROUTER_STATUS,WAN_ENABLE,PPP_LOWER]
        return verified_router_topology(self._get(paths))

    def _wifi_state(self,router=None):
        paths=[MODE,STEERING]
        radio_fields=("Enable","Status","Channel","OperatingStandards","OperatingChannelBandwidth")
        ap_fields=("Enable","Status","SSIDReference","Security/ModeEnabled","Security/ModesSupported")
        for b in (0,1):
            paths.extend(RADIOS[b]+p for p in radio_fields)
            paths.extend(SSIDS[b]+p for p in ("SSID","LowerLayers"))
            paths.extend(APS[b]+p for p in ap_fields)
        raw=self._get(paths)
        if router is None:router=self._router_mode()
        if raw.get(MODE) not in (None,"","ROUTED"):router=False
        steering=_bool(raw.get(STEERING))
        out={}
        _put(out,"wifi_24_steering_enabled",steering)
        _put(out,"wifi_24_steering",str(steering) if steering is not None else None)
        out["wifi_24_steering_writable"]=router and steering is not None and "steering" in VERIFIED_WRITES
        all_refs=True
        for b,prefix in ((0,"wifi_24"),(1,"wifi_5")):
            radio=_bool(raw.get(RADIOS[b]+"Enable"))
            ssid=_text(raw.get(SSIDS[b]+"SSID"))
            mode=_text(raw.get(APS[b]+"Security/ModeEnabled"))
            caps=_security_options(raw.get(APS[b]+"Security/ModesSupported"))
            refs=(raw.get(SSIDS[b]+"LowerLayers")=="Device/WiFi/Radios/Radio["+("RADIO2G4" if b==0 else "RADIO5G")+"]"
                  and raw.get(APS[b]+"SSIDReference")=="Device/WiFi/SSIDs/SSID["+("WL_PRIV" if b==0 else "WL_VIDEO_5G")+"]")
            all_refs=all_refs and refs
            _put(out,prefix+"_radio_enabled",radio)
            _put(out,prefix+"_ssid",ssid)
            _put(out,prefix+"_security",mode)
            _put(out,prefix+"_security_value",mode)
            _put(out,prefix+"_channel",_num(raw.get(RADIOS[b]+"Channel")))
            _put(out,prefix+"_status",_text(raw.get(RADIOS[b]+"Status")))
            _put(out,prefix+"_ap_status",_text(raw.get(APS[b]+"Status")))
            _put(out,prefix+"_standard",_text(raw.get(RADIOS[b]+"OperatingStandards")))
            _put(out,prefix+"_bandwidth",_text(raw.get(RADIOS[b]+"OperatingChannelBandwidth")))
            out[prefix+"_radio_writable"]=router and refs and radio is not None and "radio" in VERIFIED_WRITES
            # While steering is active don't guess firmware shared-profile behavior.
            out[prefix+"_profile_writable"]=router and refs and ssid is not None and mode in VERIFIED_MAIN_SECURITY and (steering is False or steering is True and b in VERIFIED_ACTIVE_STEERING_BANDS) and all(_bool(raw.get(RADIOS[i]+"Enable")) is True for i in (0,1)) and "ssid" in VERIFIED_WRITES
            out[prefix+"_security_options"]=[m for m in caps if m in VERIFIED_MAIN_SECURITY] if out[prefix+"_profile_writable"] and "security" in VERIFIED_WRITES and b in VERIFIED_ACTIVE_STEERING_BANDS else []
            out[prefix+"_password_writable"]=out[prefix+"_profile_writable"] and "password" in VERIFIED_WRITES and steering is False and mode=="WPA2_PERSONAL"
        out["wifi_24_steering_writable"]=out["wifi_24_steering_writable"] and all_refs and all(_bool(raw.get(RADIOS[i]+"Enable")) is not None for i in (0,1))
        return out

    def _guest_state(self,raw=None,router=None):
        paths=[MODE,IP_LAN+"IPv4Addresses",IP_GUEST+"IPv4Addresses",*[RADIOS[b]+"Enable" for b in (0,1)]]
        for s,a in zip(GUEST_SSIDS,GUEST_APS):
            paths.extend(s+p for p in ("SSID","Enable","Status","LowerLayers"))
            paths.extend(a+p for p in ("Enable","Status","SSIDReference","IsolationEnable","Security/ModeEnabled","Security/ModesSupported"))
        if raw is None:raw=self._get(paths)
        out={}
        if router is None:router=self._router_mode()
        if raw.get(MODE) not in (None,"","ROUTED"):router=False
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
            _put(out,prefix+"_isolation",_bool(raw.get(a+"IsolationEnable")))
            _put(out,prefix+"_enabled",ap and ssid_on if ap is not None and ssid_on is not None else None)
            _put(out,prefix+"_radio_enabled",ap and ssid_on if ap is not None and ssid_on is not None else None)
            _put(out,prefix+"_subnet",str(guestnet) if dedicated else None)
            safe=router and refs and _bool(raw.get(a+"IsolationEnable")) is True and ap is not None and ssid_on is not None and ap==ssid_on and name is not None and mode=="WPA2_PERSONAL" and _bool(raw.get(RADIOS[b]+"Enable")) is True
            out[prefix+"_radio_writable"]=safe and "guest_radio" in VERIFIED_WRITES
            out[prefix+"_profile_writable"]=safe and ap is False and "guest_ssid" in VERIFIED_WRITES
            out[prefix+"_password_writable"]=safe and ap is False and "guest_password" in VERIFIED_WRITES
            out[prefix+"_security_options"]=[]  # Only unchanged WPA2 credential was verified; mode is read-only.
        return out

    def change_guest_wifi(self,band,field,wanted):
        if type(band) is not int or band not in (0,1) or "guest_"+field not in VERIFIED_WRITES:raise FormUnavailable("Unverified guest setting")
        pref=("wifi_24_guest","wifi_5_guest")[band];s=GUEST_SSIDS[band];a=GUEST_APS[band]
        with self._lock:
            self._login()
            try:
                self._check_model()
                state=self._guest_state()
                if state.get(pref+("_radio_writable" if field=="radio" else "_password_writable" if field=="password" else "_profile_writable")) is not True:raise FormUnavailable("Verified separate WPA2 guest network required")
                if field=="radio" and type(wanted) is bool:
                    values={a+"Enable":wanted,s+"Enable":wanted}
                    check=[STEERING,*[RADIOS[b]+"Enable" for b in (0,1)]]
                    for ss,aa in zip((*SSIDS,*GUEST_SSIDS),(*APS,*GUEST_APS)):
                        check.extend(ss+f for f in ("SSID","Enable","LowerLayers"))
                        check.extend(aa+f for f in ("Enable","SSIDReference","IsolationEnable","SSIDAdvertisementEnabled","Security/ModeEnabled","Security/KeyPassphrase"))
                    before=self._get(check,False)
                    if any(before.get(p) is None for p in check) or any(not _valid_key(before.get(aa+"Security/KeyPassphrase")) for aa in (*APS,*GUEST_APS)):
                        raise FormUnavailable("Existing Wi-Fi profiles could not be verified")
                    if before[a+"IsolationEnable"] is not True or before[a+"Security/ModeEnabled"]!="WPA2_PERSONAL" or before[RADIOS[band]+"Enable"] is not True or before[a+"Enable"]!=before[s+"Enable"]:
                        raise FormUnavailable("Guest Wi-Fi guard changed")
                    if all(before.get(p)==v for p,v in values.items()):return True
                elif field=="ssid" and isinstance(wanted,str) and wanted.strip() and len(wanted.encode("utf-8"))<=32 and all(32<=ord(c)!=127 for c in wanted):
                    values={s+"SSID":wanted}
                elif field=="password" and _valid_key(wanted):
                    values={a+"Security/KeyPassphrase":wanted}
                else:raise FormUnavailable("Unsupported guest setting")
                if field!="radio":
                    check=[STEERING,*[RADIOS[b]+"Enable" for b in (0,1)]]
                    for ss,aa in zip((*SSIDS,*GUEST_SSIDS),(*APS,*GUEST_APS)):
                        check.extend(ss+f for f in ("SSID","Enable","LowerLayers"))
                        check.extend(aa+f for f in ("Enable","SSIDReference","IsolationEnable","SSIDAdvertisementEnabled","Security/ModeEnabled","Security/KeyPassphrase"))
                    before=self._get(check,False)
                    if any(before.get(p) is None for p in check) or any(not _valid_key(before.get(aa+"Security/KeyPassphrase")) for aa in (*APS,*GUEST_APS)) or before.get(a+"Enable") is not False or before.get(s+"Enable") is not False or before.get(a+"IsolationEnable") is not True:
                        raise FormUnavailable("Disabled isolated Wi-Fi profile not verified")
                try:
                    if field=="radio":
                        rows=self._exchange([_action("setValue",p,{"value":v},index=i) for i,(p,v) in enumerate(values.items())])
                        if len(rows)!=2 or any(_error(r)!="XMO_NO_ERR" for r in rows):raise MutationUncertain("No confirmed guest AP/SSID acknowledgement")
                    else:
                        for p,v in values.items():self._set(p,v)
                    time.sleep(0.5)
                    actual=self._get(list(dict.fromkeys([*values,*check])),False)
                    if any(actual.get(p)!=v for p,v in before.items() if p not in values):
                        raise MutationUncertain("Unrelated Wi-Fi fields changed")
                    for p,v in values.items():
                        back=actual.get(p)
                        if type(v) is bool:back=_bool(back)
                        if back!=v:raise MutationUncertain("Guest Wi-Fi readback differs")
                    if self._guest_state().get(pref+("_radio_writable" if field=="radio" else "_profile_writable")) is not True:raise MutationUncertain("Guest network verification lost")
                    return True
                except Sagem5655v2Error:raise MutationUncertain("Guest Wi-Fi outcome uncertain; inspect modem and do not retry") from None
            finally:self._logout()

    def change_wifi(self,band,field,wanted):
        if isinstance(field,str) and field.startswith("guest_"):return self.change_guest_wifi(band,field.removeprefix("guest_"),wanted)
        if field not in VERIFIED_WRITES:raise FormUnavailable("Unverified Wi-Fi setting")
        if type(band) is not int or band not in (0,1):raise FormUnavailable("Invalid Wi-Fi band")
        pref="wifi_24" if band==0 else "wifi_5"
        with self._lock:
            self._login()
            try:
                self._check_model()
                state=self._wifi_state()
                if field=="radio" and state.get(pref+"_radio_writable") is True and isinstance(wanted,bool):
                    path=RADIOS[band]+"Enable";old=state.get(pref+"_radio_enabled")
                    other=RADIOS[1-band]+"Enable"
                    other_pref="wifi_5" if band==0 else "wifi_24"
                    unchanged={other:state.get(other_pref+"_radio_enabled"),STEERING:state.get("wifi_24_steering_enabled")}
                    if type(old) is not bool or any(type(v) is not bool for v in unchanged.values()):
                        raise FormUnavailable("Other radio or steering state not verified")
                elif field=="steering" and band==0 and state.get(pref+"_steering_writable") is True and isinstance(wanted,bool):
                    path=STEERING;old=state.get(pref+"_steering_enabled")
                    unchanged={RADIOS[b]+"Enable":state.get(("wifi_24" if b==0 else "wifi_5")+"_radio_enabled") for b in (0,1)}
                    if type(old) is not bool or any(type(v) is not bool for v in unchanged.values()):
                        raise FormUnavailable("Radio state not verified")
                elif state.get(pref+"_profile_writable") is True and field in ("ssid","password","security"):
                    if field=="ssid" and isinstance(wanted,str) and wanted.strip() and len(wanted.encode("utf-8"))<=32 and all(ord(c)>=32 and ord(c)!=127 for c in wanted):
                        path=SSIDS[band]+"SSID";old=state.get(pref+"_ssid")
                        other_pref="wifi_5" if band==0 else "wifi_24"
                        unchanged={STEERING:state.get("wifi_24_steering_enabled"),APS[band]+"Security/ModeEnabled":state.get(pref+"_security_value"),SSIDS[1-band]+"SSID":state.get(other_pref+"_ssid")}
                        if type(unchanged[STEERING]) is not bool or not unchanged[SSIDS[1-band]+"SSID"] or unchanged[APS[band]+"Security/ModeEnabled"] not in VERIFIED_MAIN_SECURITY:
                            raise FormUnavailable("SSID independent guard not verified")
                    elif field in ("password","security"):
                        if field=="password" and state.get(pref+"_security_value")=="WPA2_PERSONAL" and state.get(pref+"_password_writable") is True:
                            if not state.get(pref+"_password_writable") or not _valid_key(wanted):raise FormUnavailable("Invalid Wi-Fi password")
                            key_path=APS[band]+"Security/KeyPassphrase"
                            try:
                                self._set(key_path,wanted)
                                time.sleep(0.5)
                                back=self._get([key_path,STEERING,APS[band]+"Security/ModeEnabled"],False)
                                if back.get(key_path)!=wanted or back.get(STEERING) is not False or back.get(APS[band]+"Security/ModeEnabled")!="WPA2_PERSONAL":
                                    raise MutationUncertain("Password state not verified")
                            except Sagem5655v2Error:raise MutationUncertain("Password save outcome uncertain") from None
                            return True
                        if field=="security" and band in VERIFIED_ACTIVE_STEERING_BANDS and wanted in VERIFIED_MAIN_SECURITY:
                            return self._change_verified_legacy_mode(band,wanted,state,pref)
                        raise FormUnavailable("Unverified main Wi-Fi change")
                    else:raise FormUnavailable("Unsupported Wi-Fi value")
                else:raise FormUnavailable("Wi-Fi form or mode not verified")
                if old==wanted:return True
                try:
                    self._set(path,wanted)
                    time.sleep(0.5)
                    verified=self._get([path,*unchanged] if field in ("radio","steering","ssid") else [path],False)
                    if field in ("radio","steering") and any(_bool(verified.get(p))!=v for p,v in unchanged.items()):
                        raise MutationUncertain("Other radio or steering readback differs")
                    if field=="ssid" and any(verified.get(p)!=v for p,v in unchanged.items()):
                        raise MutationUncertain("SSID guard changed during save")
                    actual=verified.get(path)
                    if isinstance(wanted,bool):actual=_bool(actual)
                    if actual!=wanted:raise MutationUncertain("No verified readback")
                except Sagem5655v2Error:
                    raise MutationUncertain("Write outcome uncertain") from None
                return True
            finally:self._logout()

    def _change_verified_legacy_mode(self,band,wanted,state,pref):
        """Set the verified mode only, require both existing keys to stay exact."""
        path=APS[band]+"Security/ModeEnabled"
        if wanted not in state.get(pref+"_security_options",[]) or state.get(pref+"_security_value") not in VERIFIED_MAIN_SECURITY:
            raise FormUnavailable("Unverified security mode")
        if wanted==state.get(pref+"_security_value"):return True
        keys=[APS[b]+"Security/KeyPassphrase" for b in (0,1)]
        check=[*keys,STEERING,*[RADIOS[b]+"Enable" for b in (0,1)],*[SSIDS[b]+"SSID" for b in (0,1)],APS[1-band]+"Security/ModeEnabled"]
        before=self._get(check,False)
        if any(not _valid_key(before.get(k)) for k in keys) or type(before.get(STEERING)) is not bool or before.get(STEERING)!=state.get("wifi_24_steering_enabled") or any(before.get(p) is None for p in check):
            raise FormUnavailable("Could not verify existing Wi-Fi profiles")
        try:
            self._set(path,wanted)
            time.sleep(0.5)
            after=self._get([path,*check],False)
            if after.get(path)!=wanted or any(after.get(p)!=before[p] for p in check):
                raise MutationUncertain("Security mode or independent profile readback differs")
        except Sagem5655v2Error:raise MutationUncertain("Security save outcome uncertain") from None
        return True

    def _fresh_nat(self):
        self._check_model()
        if not self._router_mode():raise FormUnavailable("Verified router topology required")
        raw=self._get([IP_LAN+"IPv4Addresses",NAT],False)
        lans=_rows(raw.get(IP_LAN+"IPv4Addresses"),"IPv4Address")
        valid=[x for x in lans if str(x.get("Status") or "ENABLED").upper()=="ENABLED" and private_ipv4(x.get("IPAddress")) and isinstance(x.get("SubnetMask"),str)]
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
        if "nat" not in VERIFIED_WRITES or action not in ("add","delete","edit") or not isinstance(rule,dict):raise FormUnavailable("Invalid or unverified forwarding operation")
        with self._lock:
            self._login()
            try:
                ip,mask,(before,dmz)=self._fresh_nat()
                old={r["id"]:r for r in before}
                if action=="add":
                    try:
                        wanted=valid_rule(rule,ip,mask)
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
                    except Sagem5655v2Error:raise MutationUncertain("Forwarding save outcome uncertain; inspect table; no retry") from None
                if action=="edit":
                    prior=rule.get("rule");name=rule.get("description");enabled=rule.get("enabled")
                    if not isinstance(prior,dict) or not isinstance(name,str) or not 1<=len(name)<=64 or any(ord(c)<32 or ord(c)==127 for c in name) or type(enabled) is not bool:raise FormUnavailable("Invalid rule edit")
                    uid=prior.get("id");current=old.get(uid)
                    if current is None or prior!=current or current.get("origin")!="Static":raise FormUnavailable("User rule changed or not editable")
                    path=self._nat_uid(uid)
                    writes=[]
                    if current.get("enabled") is True and enabled is False:writes.append(("Enable",False,"enabled"))
                    if current.get("description")!=name:writes.append(("Description",name,"description"))
                    if current.get("enabled") is False and enabled is True:writes.append(("Enable",True,"enabled"))
                    try:
                        for prop,value,attribute in writes:
                            self._set(path+"/"+prop,value)
                            old[uid]={**old[uid],attribute:value}
                            after,after_dmz=self._nat_readback()
                            if {r["id"]:r for r in after}!=old or after_dmz!=dmz:raise MutationUncertain("Rule edit readback mismatch")
                        return True
                    except Sagem5655v2Error:raise MutationUncertain("Rule edit uncertain; inspect table; no retry") from None
                uid=rule.get("id");current=old.get(uid)
                if current is None or current!=rule or current.get("origin")!="Static":raise FormUnavailable("User rule changed or not deletable")
                path=self._nat_uid(uid)
                try:
                    rows=self._exchange([_action("deleteChild",path)])
                    if len(rows)!=1 or _error(rows[0])!="XMO_NO_ERR":raise MutationUncertain("No confirmed rule deletion")
                    final,final_dmz=self._nat_readback()
                    if {r["id"]:r for r in final}!={k:v for k,v in old.items() if k!=uid} or final_dmz!=dmz:raise MutationUncertain("Rule deletion readback differs")
                    return True
                except Sagem5655v2Error:raise MutationUncertain("Forwarding deletion uncertain; inspect table; no retry") from None
            finally:self._logout()

    def change_dmz(self,data,confirmed):
        if "dmz" not in VERIFIED_WRITES or confirmed is not True:raise FormUnavailable("DMZ confirmation required or unverified")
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
                except Sagem5655v2Error:raise MutationUncertain("DMZ outcome uncertain; inspect modem and do not retry") from None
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
                except Sagem5655v2Error:return "uncertain"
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


def verified_router_topology(raw):
    if not isinstance(raw,dict) or raw.get(MODE) not in (None,"","ROUTED"):return False
    if _bool(raw.get(DHCP_ENABLE)) is not True:return False
    if _bool(raw.get(BRIDGE_ENABLE)) is not False or _bool(raw.get(ROUTER_ENABLE)) is not True or raw.get(WAN_LOWER)!=PPP_DATA or _bool(raw.get(PPP_ENABLE)) is not True:return False
    if raw.get(BRIDGE_LOWER)!=VLAN_DATA or _bool(raw.get(ROUTER_DEFAULT)) is not True or raw.get(ROUTER_STATUS)!="ENABLED" or _bool(raw.get(WAN_ENABLE)) is not True or raw.get(PPP_LOWER)!=VLAN_DATA:return False
    lanrows=[r for r in _rows(raw.get(IP_LAN+"IPv4Addresses"),"IPv4Address") if str(r.get("Status") or "ENABLED").upper()=="ENABLED" and private_ipv4(r.get("IPAddress"))]
    if len(lanrows)!=1:return False
    try:net=ipaddress.IPv4Network((lanrows[0]["IPAddress"],lanrows[0]["SubnetMask"]),strict=False)
    except (ValueError,TypeError,KeyError):return False
    natrows=_rows(raw.get(NAT_IF),"InterfaceSetting")
    matching=[r for r in natrows if r.get("Interface")==IP_DATA and _bool(r.get("Enable")) is True and r.get("SourceIP")==str(net)]
    return len(matching)>=1 and not any(r.get("Interface")==IP_DATA and _bool(r.get("Enable")) is False for r in natrows)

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
        catv=row.get("CATV")
        if isinstance(catv,dict):
            _put(out,"catv_status",_text(catv.get("Status")))
            if str(catv.get("Status","")).upper() in ("UP","OPERATIONAL","ENABLED"):
                for key,target in (("RfRxOpticalPower","catv_rx_raw"),("RfVoltage","catv_voltage_raw")):
                    n=_num(catv.get(key))
                    if n is not None and n not in (-2147483648,2147483647):out[target]=n


def _parse_stats(out,prefix,stats):
    if not isinstance(stats,dict):return
    for side,field in (("rx","Received"),("tx","Sent")):
        for unit in ("Bytes","Packets","Errors"):
            v=_num(stats.get(unit+field))
            if v is not None and v>=0:_put(out,prefix+"_"+side+"_"+unit.lower(),v)

def _parse_interfaces(out,raw):
    for row in _rows(raw,"Interface"):
        m=re.fullmatch(r"PHY([1-4])",str(row.get("Alias","")))
        if row.get("Alias")=="PHY5_HPNA":prefix="hpna"
        elif m:prefix="eth"+m.group(1)
        else:continue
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

MAINTENANCE={}  # No maintenance writes until this model has verified native operations.
