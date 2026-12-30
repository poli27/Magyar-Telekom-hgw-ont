"""Model-specific PG2390G pinned private LAN REST client."""
from __future__ import annotations
from datetime import datetime,timezone
from hashlib import sha256
from hmac import compare_digest
from http.client import HTTPSConnection,HTTPException
from urllib.parse import urlencode
import ipaddress,json,re,socket,ssl,threading,time
from .clients import parse_clients
from . import native_diagnostics as diag
from .nat import NatError,valid_rule,valid_dmz,overlap,parse_mappings
AUTH="/api/v1/auth/token"
BASE="/api/int"
COMMON=BASE+"/common-data";DASH=BASE+"/dashboard";LAN4=BASE+"/lan/ipv4/";LAN6=BASE+"/lan/ipv6/"
WANLIST=BASE+"/wan/list";WANSTATUS=BASE+"/wan/status";WIFIINFO=BASE+"/wifi/info/"
MAIN=(BASE+"/wifi/main/2.4",BASE+"/wifi/main/5")
GUEST=(BASE+"/wifi/guest/2.4",BASE+"/wifi/guest/5")
GUEST_MODES=("WPA2-Personal","WPA3-Personal","WPA2-WPA3-Personal")
STEER=BASE+"/wifi/band-steering/";NAT=BASE+"/port-forwarding/";DMZ=BASE+"/dmz-host/";POWER=BASE+"/power/";STATUS=BASE+"/status"
CLIENTS=BASE+"/device-list"
READ_PATHS=frozenset((*diag.PATHS.values(),CLIENTS,COMMON,DASH,LAN4,LAN6,WANLIST,WANSTATUS,WIFIINFO,*MAIN,*GUEST,STEER,NAT,DMZ,POWER,STATUS))
# Main controls verified as native single-field PATCH/readback on isolated 1.0.6.
# Active-steering side effects are not fully verified, so those writes remain off.
WIFI_FIELDS=frozenset({"SSID","Password","ModeEnabled","Enable"})
SHARED_PROFILE_EXPERIMENTAL=False
STEERING_VERIFIED=False
VERIFIED_FIRMWARE="1.0.6"
MAIN_MODES=("WPA2-Personal","WPA2-WPA3-Personal")
NAT_VERIFIED=True
DMZ_VERIFIED=True
MAINTENANCE={"system_reboot":("POST",BASE+"/command/reboot"),"system_reset":("POST",BASE+"/command/reset")}
SAFE_MODES=("WPA2-Personal","WPA3-Personal","WPA2-WPA3-Personal","WPA3-Personal-Compatibility")
NETWORKS=tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
MAX_BODY=3_000_000

class KaonError(Exception):pass
class AuthenticationError(KaonError):pass
class CertificateError(KaonError):pass
class FormUnavailable(KaonError):pass
class MutationUncertain(KaonError):pass
class ConnectionUnavailable(KaonError):pass

def private_ipv4(host):
    try:return any(ipaddress.IPv4Address(host) in n for n in NETWORKS)
    except (ValueError,TypeError):return False

def _context():
    c=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);c.check_hostname=False;c.verify_mode=ssl.CERT_NONE
    return c

def discover_fingerprint(host):
    if not private_ipv4(host):raise CertificateError("Private IPv4 required")
    try:
        with socket.create_connection((host,443),timeout=10) as s:
            with _context().wrap_socket(s,server_hostname=host) as t:return sha256(t.getpeercert(binary_form=True)).hexdigest()
    except (OSError,ValueError):raise CertificateError("Unable to read modem certificate") from None

class _Pinned(HTTPSConnection):
    def __init__(self,host,pin):
        super().__init__(host,443,timeout=25,context=_context());self.pin=pin
    def connect(self):
        super().connect()
        if not compare_digest(sha256(self.sock.getpeercert(binary_form=True)).hexdigest(),self.pin):
            self.close();raise CertificateError("Modem certificate changed")

def _text(v):
    if isinstance(v,str) and v and len(v)<=255:return v
    return None

def _number(v):
    if isinstance(v,bool):return None
    if isinstance(v,int):return v
    try:
        n=float(v)
        if not (-1e20<n<1e20):return None
        return int(n) if n.is_integer() else n
    except (TypeError,ValueError):return None

def _bool(v):
    if isinstance(v,bool):return v
    if v in ("1","true","True",1,"on","On"):return True
    if v in ("0","false","False",0,"off","Off"):return False
    return None

def _put(out,k,v):
    if v is not None:out[k]=v

def _dict(v):return v if isinstance(v,dict) else {}
def _safe_key(v):
    return isinstance(v,str) and 8<=len(v)<=63 and v.strip() and not re.fullmatch(r"[*xX]+",v) and all(32<=ord(c)<=126 for c in v)
def _safe_ssid(v):
    return isinstance(v,str) and bool(v.strip()) and len(v.encode("utf-8"))<=32 and all(32<=ord(c)!=127 for c in v)
def _mode_options(v):
    if isinstance(v,dict):v=[key for key,enabled in v.items() if _bool(enabled) is not False]
    elif isinstance(v,str):v=[p.strip() for p in v.split(",")]
    if not isinstance(v,list):return []
    return [mode for mode in SAFE_MODES if mode in v]
def _label(v):
    n=_bool(v)
    return "Bekapcsolva" if n is True else "Kikapcsolva" if n is False else None
def _ip(v):
    try:
        addr=ipaddress.ip_address(v)
        return str(addr) if not addr.is_unspecified else None
    except (ValueError,TypeError):return None

class KaonClient:
    def __init__(self,host,username,password,fingerprint,expected_id=None):
        if not private_ipv4(host) or not re.fullmatch(r"[a-fA-F0-9]{64}",fingerprint or ""):
            raise CertificateError("Private IPv4 and approved fingerprint required")
        if username!="admin" or not isinstance(password,str) or not password:
            raise AuthenticationError("Administrator credentials required")
        self.host=host;self.user=username;self._password=password;self.fingerprint=fingerprint.lower()
        self.expected_id=expected_id.lower() if expected_id else None
        self._lock=threading.RLock();self._token=None;self._reset_pending=False;self._pause_until=0.0

    def _http(self,method,path,body=None,*,diagnostic_deadline=None):
        login=(method,path)==("POST",AUTH)
        logout=(method,path)==("DELETE",AUTH)
        if not (login or logout or method=="GET" and path in READ_PATHS and body is None or self._valid_write(method,path,body)):
            raise KaonError("Unsupported API")
        h={"Accept":"application/json","Connection":"close","Origin":"https://"+self.host,"Referer":"https://"+self.host+"/","X-Requested-With":"XMLHttpRequest"}
        if login:
            if body is not None:raise KaonError("Unexpected login body")
            data=urlencode({"username":self.user,"password":self._password}).encode("utf-8")
            h["Content-Type"]="application/x-www-form-urlencoded"
        else:
            if not self._token:raise AuthenticationError("No verified session")
            h["Authorization"]="Bearer "+self._token
            h["Content-Type"]="application/json"
            data=json.dumps(body,separators=(",",":"),ensure_ascii=False).encode("utf-8") if body is not None else None
        if path in diag.PATHS.values() and (diagnostic_deadline is None or diagnostic_deadline<=time.monotonic()):raise FormUnavailable("Diagnostic deadline unavailable")
        c=_Pinned(self.host,self.fingerprint)
        if path in diag.PATHS.values():c.timeout=min(25,diagnostic_deadline-time.monotonic())
        try:
            c.request(method,path,data,h)
            r=c.getresponse()
            if r.status in (401,403):raise AuthenticationError("Modem declined authorization")
            if method=="GET" or login:
                if r.status!=200:raise KaonError("Unexpected modem response")
            elif path in diag.PATHS.values() and method=="POST" and r.status!=204:raise KaonError("No verified diagnostic start acknowledgement")
            elif method=="PATCH" and r.status!=204:raise KaonError("No verified PATCH acknowledgement")
            elif (method,path) in MAINTENANCE.values():
                if r.status!=200:raise KaonError("No verified maintenance acknowledgement")
            elif NAT_VERIFIED and method=="POST" and path==NAT and r.status!=201:raise KaonError("No verified port creation acknowledgement")
            elif NAT_VERIFIED and method=="DELETE" and path.startswith(NAT) and r.status!=204:raise KaonError("No verified port deletion acknowledgement")
            elif r.status not in (200,201,204):raise KaonError("Unexpected modem response")
            if path in diag.PATHS.values():
                raw=bytearray()
                while True:
                    remaining=diagnostic_deadline-time.monotonic()
                    if remaining<=0:raise ConnectionUnavailable("Diagnostic deadline expired")
                    if c.sock is not None:c.sock.settimeout(min(25,remaining))
                    chunk=r.read1(min(4096,65537-len(raw)))
                    if not chunk:break
                    raw.extend(chunk)
                    if len(raw)>65536:raise KaonError("Diagnostic response too large")
            else:raw=r.read(MAX_BODY+1)
            if len(raw)>MAX_BODY:raise KaonError("Response too large")
            if not raw:return None
            try:return json.loads(raw)
            except (ValueError,UnicodeError):raise KaonError("Invalid response format") from None
        except KaonError:raise
        except (OSError,HTTPException,ValueError):raise ConnectionUnavailable("Modem connection failed") from None
        finally:c.close()

    def _login(self):
        if self._reset_pending or time.monotonic()<self._pause_until:raise KaonError("Maintenance pending")
        self._token=None;self._read_failed=False
        raw=self._http("POST",AUTH)
        if not isinstance(raw,dict) or str(raw.get("token_type","")).lower()!="bearer":
            raise AuthenticationError("Unverified login response")
        token=raw.get("access_token")
        if not isinstance(token,str) or not re.fullmatch(r"[a-zA-Z0-9._~+/-]{8,8192}=*",token):
            raise AuthenticationError("Invalid access token")
        self._token=token

    def close(self):
        if self._token:
            try:self._http("DELETE",AUTH,{})
            except KaonError:pass
            finally:self._token=None

    def _get(self,path):
        if path not in READ_PATHS:raise FormUnavailable("Unverified read path")
        return self._http("GET",path)

    def _optional(self,path):
        if getattr(self,"_read_failed",False):return None
        try:return self._get(path)
        except AuthenticationError:raise
        except ConnectionUnavailable:
            self._read_failed=True
            return None
        except KaonError:return None

    def _identify(self):
        common=self._get(COMMON);dashboard=self._get(DASH)
        if not isinstance(common,dict) or common.get("ModelName")!="Kaon PG2390G" or not isinstance(dashboard,dict):
            raise KaonError("Not a verified PG2390G")
        router=_dict(dashboard.get("RouterStatus"));serial=router.get("SerialNumber")
        if router.get("ModelName")!="Kaon PG2390G" or not isinstance(serial,str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,80}",serial):
            raise KaonError("Unverified PG2390G device identity")
        ident=serial.lower()
        if self.expected_id is not None and not compare_digest(self.expected_id,ident):raise KaonError("Modem serial mismatch")
        if self.expected_id is None:self.expected_id=ident
        return common,dashboard

    def poll(self):
        with self._lock:
            self._login()
            try:
                common,dashboard=self._identify()
                out={"model":"Kaon PG2390G","vendor":"Kaon","device_id":self.expected_id}
                router=_dict(dashboard.get("RouterStatus"))
                for key,target in (("HardwareVersion","hardware_version"),("SoftwareVersion","firmware"),("CurrentLocalTime","sys_time")):
                    _put(out,target,_text(router.get(key)))
                _put(out,"uptime",_number(router.get("UpTime")))
                _put(out,"voip_enabled",_label(common.get("VoipEnabled")))
                _put(out,"voip_status",_text(common.get("VoipStatus")))
                _put(out,"gateway",_ip(common.get("Gateway")))
                optics=_dict(dashboard.get("OntInformation"))
                _put(out,"pon_status",_text(optics.get("SendingStatus")))
                # Values are not real measurements on an offline optical link.
                measured=any(_number(optics.get(k)) not in (None,0) for k in ("Temperature","Voltage","TxPower","RxPower","Bias"))
                if measured and str(optics.get("SendingStatus","")).lower() in ("up","connected","operational"):
                    for key,target in (("Temperature","temperature_raw"),("Voltage","voltage_raw"),("Bias","bias_raw"),("TxPower","tx_power_raw"),("RxPower","rx_power_raw"),("TxRefMin","tx_ref_min_raw"),("TxRefMax","tx_ref_max_raw"),("RxRefMin","rx_ref_min_raw"),("RxRefMax","rx_ref_max_raw")):
                        val=_number(optics.get(key))
                        if val is not None and val!=-2147483648:_put(out,target,val)
                    # Calibrated display enabled only with verified units.
                mem=_dict(dashboard.get("MemoryUsage"));t=_number(mem.get("Total"));f=_number(mem.get("Free"))
                _put(out,"memory_total",t);_put(out,"memory_free",f)
                if t and f is not None and 0<=f<=t:out["memory_usage"]=round((t-f)/t*100,2)
                lan=_dict(dashboard.get("Lan"));wan=_dict(dashboard.get("Wan"));wifi=_dict(dashboard.get("Wifi"))
                _put(out,"lan_ipv4",_ip(lan.get("IPAddress")))
                _put(out,"lan_mac",_text(lan.get("MACAddress")))
                for k,target in (("IpAddressV4","wan_ipv4"),("IpAddressV6","wan_ipv6"),("Gateway","wan_gateway"),("GatewayV6","wan_gateway_v6")):
                    _put(out,target,_ip(wan.get(k)))
                for k,target in (("ConnectionMode","wan_mode"),("WanMode","wan_media"),("WanIPv4Mode","wan_ipv4_mode")):
                    _put(out,target,_text(wan.get(k)))
                _put(out,"bridge_status",_label(wan.get("isBridge")))
                _put(out,"mobile_backup",_label(wan.get("isMobileBackup")))
                _put(out,"wan_rx_bytes",_number(wan.get("BytesReceived")))
                _put(out,"wan_tx_bytes",_number(wan.get("BytesSent")))
                dns=wan.get("DNS")
                if isinstance(dns,str):_put(out,"dns",_text(dns))
                elif isinstance(dns,list):
                    _put(out,"dns",_text(", ".join(v for v in dns if isinstance(v,str))))
                lan4=self._optional(LAN4);lan6=self._optional(LAN6)
                if isinstance(lan4,dict):
                    _put(out,"lan_ipv4",_ip(lan4.get("IPAddress")))
                    _put(out,"lan_mask",_text(lan4.get("SubnetMask")))
                    for k,target in (("DHCPEnable","dhcp_enabled"),("MinAddress","dhcp_start"),("MaxAddress","dhcp_end"),("LeaseTime","dhcp_lease")):
                        _put(out,target,_label(lan4.get(k)) if k=="DHCPEnable" else _text(str(lan4.get(k))) if lan4.get(k) is not None else None)
                if isinstance(lan6,dict):
                    _put(out,"lan_ipv6",_ip(lan6.get("IPAddress")))
                    _put(out,"lan_ipv6_prefix",_text(lan6.get("Prefix")))
                out.update(self._wifi_state(wan,wifi,[self._optional(p) for p in MAIN],self._optional(STEER),router.get("SoftwareVersion")))
                guests=[self._optional(p) for p in GUEST]
                for path,key in ((WANLIST,"wan_interfaces"),(WANSTATUS,"wan_interface_status")):
                    rows=self._optional(path)
                    if isinstance(rows,list):
                        sanitized=[]
                        for row in rows[:32]:
                            if isinstance(row,dict):
                                item={}
                                for attr in ("Name","Alias","Status","ConnectionStatus","Protocol","Mode","Type","IPAddress","IpAddressV4","IpAddressV6","Gateway","GatewayV6","Interface"):
                                    _put(item,attr,_text(row.get(attr)))
                                if item:sanitized.append(item)
                        out[key]=sanitized
                wifirows=self._optional(WIFIINFO)
                if isinstance(wifirows,list):
                    sanitized=[]
                    for row in wifirows[:16]:
                        if not isinstance(row,dict):continue
                        band=str(row.get("Band"));kind=row.get("Type")
                        if band not in ("2.4","5") or kind not in ("main","guest"):continue
                        item={"band":band,"type":kind}
                        for attr,target in (("SSID","ssid"),("Encryption","security"),("MACAddress","mac")):_put(item,target,_text(row.get(attr)))
                        _put(item,"channel",_number(row.get("Channel")));_put(item,"enabled",_bool(row.get("Enable")))
                        sanitized.append(item)
                        pref=("wifi_24" if band=="2.4" else "wifi_5")+("_guest" if kind=="guest" else "")
                        _put(out,pref+"_bssid",item.get("mac"));_put(out,pref+"_security",item.get("security"))
                    out["wifi_interfaces"]=sanitized
                out.update(self._guest_state(wan,wifi,guests))
                _put(out,"mlo_enabled",_label(wifi.get("MLOEnabled")))
                _put(out,"wifi_enabled",_label(wifi.get("WiFiEnabled")))
                _put(out,"wifi_extended",_label(wifi.get("Extended")))
                power=self._optional(POWER)
                if isinstance(power,dict):
                    for key,target in (("Radio2G","power_radio_24"),("Radio5G","power_radio_5"),("Standby","power_standby"),("RFOver","power_rf_over")):
                        v=power.get(key);_put(out,target,_label(v) or _text(v))
                status=self._optional(STATUS)
                if isinstance(status,dict):_put(out,"status",_text(status.get("Status")))
                rules=self._optional(NAT)
                parsed=self._parse_forwarding(rules)
                if parsed is not None:
                    out["port_forward_available"]=True;out["port_forward_count"]=len(parsed);out["port_forward_rules"]=parsed
                    out["port_forward_writable"]=NAT_VERIFIED and _bool(wan.get("isBridge")) is False and bool(out.get("lan_ipv4")) and bool(out.get("lan_mask"))
                dmz=self._optional(DMZ)
                if isinstance(dmz,dict) and isinstance(dmz.get("DestIP"),str) and _bool(dmz.get("Enable")) is not None:
                    out["dmz_enabled"]=_bool(dmz["Enable"]);out["dmz_status"]=_label(dmz["Enable"])
                    out["dmz_destination"]=dmz["DestIP"] or "—";out["dmz_writable"]=DMZ_VERIFIED and _bool(wan.get("isBridge")) is False and bool(out.get("lan_ipv4")) and bool(out.get("lan_mask"))
                try:
                    clients=parse_clients(self._optional(CLIENTS))
                except AuthenticationError:raise
                except (KaonError,ValueError):
                    out["client_list_status"]="unavailable"
                else:
                    out["client_list_status"]="available"
                    out["connected_clients"]=clients
                    out["connected_clients_count"]=sum(row["online"] is True for row in clients)
                out["last_success"]=datetime.now(timezone.utc)
                return out
            finally:self.close()

    def _wifi_state(self,wan,wifi,mains,steer,firmware=None):
        out={}
        steering=_bool(_dict(steer).get("Enabled"))
        if steering is None:steering=_bool(wifi.get("BandSteeringEnabled"))
        _put(out,"wifi_24_steering_enabled",steering)
        _put(out,"wifi_24_steering",_label(steering))
        allowed=firmware==VERIFIED_FIRMWARE and _bool(wan.get("isBridge")) is False
        out["wifi_24_steering_writable"]=allowed and steering is not None and STEERING_VERIFIED
        bands=wifi.get("Bands")
        for i,prefix in enumerate(("wifi_24","wifi_5")):
            band=("2.4","5")[i]
            matches=[x for x in bands if isinstance(x,dict) and str(x.get("Band"))==band] if isinstance(bands,list) else []
            row=matches[0] if len(matches)==1 else {}
            for key,target in (("MainSSID","ssid"),("GuestSSID","guest_ssid"),("OperatingChannelBandwidth","bandwidth")):
                _put(out,prefix+"_"+target,_text(row.get(key)))
            _put(out,prefix+"_channel",_number(row.get("Channel")))
            _put(out,prefix+"_ap_status",_bool(row.get("MainEnable")))
            _put(out,prefix+"_guest_enabled",_bool(row.get("GuestEnable")))
            main=mains[i]
            if isinstance(main,dict):
                _put(out,prefix+"_ssid",_text(main.get("SSID")))
                _put(out,prefix+"_security",_text(main.get("ModeEnabled")))
                _put(out,prefix+"_security_value",_text(main.get("ModeEnabled")))
                _put(out,prefix+"_status",_text(main.get("Status")))
                _put(out,prefix+"_radio_enabled",_bool(main.get("Enable")))
                _put(out,prefix+"_physical_radio_enabled",_bool(main.get("RadioEnable")))
                _put(out,prefix+"_channel",_number(main.get("ChannelCurrent")))
                _put(out,prefix+"_bandwidth",_text(main.get("OperatingChannelBandwidth")))
                _put(out,prefix+"_bandwidth_target",_text(main.get("BandwidthTarget")))
            supported=[m for m in _mode_options(_dict(main).get("ModesAvailable")) if m in MAIN_MODES];current=_dict(main).get("ModeEnabled")
            out[prefix+"_profile_writable"]=allowed and steering is False and current in supported and _safe_ssid(_dict(main).get("SSID")) and bool(WIFI_FIELDS & {"SSID","Password","ModeEnabled"})
            out[prefix+"_radio_writable"]=allowed and steering is False and _bool(_dict(main).get("Enable")) is not None and "Enable" in WIFI_FIELDS
            out[prefix+"_security_options"]=supported if "ModeEnabled" in WIFI_FIELDS and out[prefix+"_profile_writable"] else []
            out[prefix+"_password_writable"]=out[prefix+"_profile_writable"] and steering is False and "Password" in WIFI_FIELDS
            out[prefix+"_ssid_writable"]=out[prefix+"_profile_writable"] and "SSID" in WIFI_FIELDS
        # Native steering aliases the 5 GHz profile to the shared endpoint;
        # use independent native endpoints and verify exactly this alias.
        return out

    def _guest_state(self,wan,wifi,guests):
        out={}
        router=_bool(wan.get("isBridge")) is False
        for i,pref in enumerate(("wifi_24_guest","wifi_5_guest")):
            g=_dict(guests[i]);band=("2.4","5")[i]
            rows=wifi.get("Bands")
            matches=[r for r in rows if isinstance(r,dict) and str(r.get("Band"))==band] if isinstance(rows,list) else []
            valid_band=len(matches)==1 and ("Band" not in g or str(g.get("Band"))==band)
            enabled=_bool(g.get("Enable"));isolated=_bool(g.get("IsolationEnable"));main=_bool(g.get("MainWifiEnabled"))
            current=g.get("ModeEnabled");modes=[m for m in _mode_options(g.get("ModesAvailable")) if m in GUEST_MODES]
            _put(out,pref+"_ssid",_text(g.get("SSID")))
            _put(out,pref+"_enabled",enabled)
            _put(out,pref+"_radio_enabled",enabled)
            _put(out,pref+"_security",_text(current))
            _put(out,pref+"_security_value",_text(current))
            _put(out,pref+"_isolation",isolated)
            _put(out,pref+"_main_enabled",main)
            _put(out,pref+"_advertisement",_bool(g.get("SSIDAdvertisementEnabled")))
            _put(out,pref+"_max_clients",_number(g.get("APMaxAssociatedDevices")))
            safe=router and valid_band and isolated is True and enabled is not None and _safe_ssid(g.get("SSID")) and current in modes
            out[pref+"_radio_writable"]=safe and (main is True or enabled is True)
            out[pref+"_profile_writable"]=safe
            out[pref+"_ssid_writable"]=safe
            out[pref+"_password_writable"]=safe
            out[pref+"_security_options"]=modes if safe else []
        return out

    def change_guest_wifi(self,band,field,wanted):
        if type(band) is not int or band not in (0,1):raise FormUnavailable("Invalid guest Wi-Fi band")
        pref=("wifi_24_guest","wifi_5_guest")[band];path=GUEST[band]
        with self._lock:
            self._login()
            try:
                _,dash=self._identify();wan=_dict(dash.get("Wan"));wifi=_dict(dash.get("Wifi"))
                guest=self._get(path);guests=[None,None];guests[band]=guest
                state=self._guest_state(wan,wifi,guests)
                if state.get(pref+"_profile_writable") is not True:raise FormUnavailable("Verified isolated guest profile required")
                enabled=_bool(guest.get("Enable"));mode=guest.get("ModeEnabled")
                if field=="radio" and type(wanted) is bool:
                    if wanted and _bool(guest.get("MainWifiEnabled")) is not True:raise FormUnavailable("Main Wi-Fi must be enabled")
                    if enabled is wanted:return True
                    payload={"Enable":int(wanted)}
                elif field in ("ssid","password","security"):
                    # Native verified full-profile PATCH preserves remaining fields.
                    name=guest.get("SSID");key=guest.get("Password")
                    if field=="ssid" and _safe_ssid(wanted):name=wanted
                    elif field=="password" and _safe_key(wanted):key=wanted
                    elif field=="security" and wanted in state[pref+"_security_options"]:mode=wanted
                    else:raise FormUnavailable("Invalid guest profile setting")
                    if not _safe_key(key):raise FormUnavailable("Valid current or new guest credential required")
                    if enabled and _bool(guest.get("MainWifiEnabled")) is not True:raise FormUnavailable("Main Wi-Fi must be enabled")
                    payload={"SSID":name,"Password":key,"ModeEnabled":mode,"Enable":int(enabled)}
                else:raise FormUnavailable("Invalid guest setting")
                def check():
                    back=_dict(self._get(path))
                    if _bool(back.get("IsolationEnable")) is not True:return False
                    if "Band" in back and str(back["Band"])!=("2.4","5")[band]:return False
                    for k,v in payload.items():
                        actual=back.get(k)
                        if k=="Enable":
                            if _bool(actual) is not bool(v):return False
                        elif k=="Password":
                            if not isinstance(actual,str) or not compare_digest(actual,v):return False
                        elif actual!=v:return False
                    return True
                try:
                    self._http("PATCH",path,payload)
                    self._verify_until(check)
                    return True
                except KaonError:raise MutationUncertain("Guest Wi-Fi outcome uncertain, do not repeat automatically") from None
            finally:self.close()

    def _parse_forwarding(self,raw):
        if not isinstance(raw,list) or len(raw)>128:return None
        rows={}
        for item in raw:
            if not isinstance(item,dict) or not re.fullmatch(r"[1-9][0-9]{0,8}",str(item.get("Id",""))):return None
            id=str(item["Id"])
            if id in rows:return None
            row=dict(item)
            rows[id]=row
        parsed=parse_mappings(rows)
        if parsed is None:return None
        for row in parsed:
            if row.get("external_port") is None or row.get("internal_port") is None or row.get("enabled") is None or not row.get("protocol") or not row.get("internal_client"):return None
        return parsed

    def _valid_write(self,method,path,body):
        if method=="POST" and path in diag.PATHS.values():return diag.valid_payload(path,body)
        if (method,path) in MAINTENANCE.values():return body=={}
        if method=="PATCH" and path in GUEST:
            if not isinstance(body,dict):return False
            if set(body)=={"Enable"}:return type(body["Enable"]) is int and body["Enable"] in (0,1)
            return (set(body)=={"SSID","Password","ModeEnabled","Enable"} and _safe_ssid(body.get("SSID"))
                    and _safe_key(body.get("Password")) and body.get("ModeEnabled") in GUEST_MODES
                    and type(body["Enable"]) is int and body["Enable"] in (0,1))
        if method=="PATCH" and path in MAIN:
            if not isinstance(body,dict) or len(body)!=1 or not set(body)<=WIFI_FIELDS:return False
            for key,val in body.items():
                if key=="SSID" and _safe_ssid(val):continue
                if key=="Password" and _safe_key(val):continue
                if key=="Enable" and type(val) is int and val in (0,1):continue
                if key=="ModeEnabled" and val in MAIN_MODES:continue
                return False
            return True
        if STEERING_VERIFIED and method=="PATCH" and path==STEER:
            if body=={"Enabled":0} or body=={"Enabled":1,"Encryption":"WPA2-WPA3-Personal"}:return True
            return SHARED_PROFILE_EXPERIMENTAL and isinstance(body,dict) and set(body)=={"SSID","Password","Encryption"} and _safe_ssid(body.get("SSID")) and _safe_key(body.get("Password")) and body.get("Encryption") in SAFE_MODES
        if DMZ_VERIFIED and method=="PATCH" and path==DMZ:
            return isinstance(body,dict) and set(body)=={"DestIP","Enable"} and type(body["Enable"]) is int and body["Enable"] in (0,1) and isinstance(body["DestIP"],str) and private_ipv4(body["DestIP"])
        if NAT_VERIFIED and method=="POST" and path==NAT:
            return isinstance(body,dict) and set(body)=={"Description","Enable","ExternalPort","InternalClient","InternalPort","Protocol","RemoteHost"} and body["Enable"]==1 and body["RemoteHost"]=="" and body["Protocol"] in ("TCP","UDP") and private_ipv4(body["InternalClient"]) and all(isinstance(body[k],str) and re.fullmatch(r"[1-9][0-9]{0,4}",body[k]) and 1<=int(body[k])<=65535 for k in ("ExternalPort","InternalPort")) and isinstance(body["Description"],str) and 1<=len(body["Description"])<=64
        if NAT_VERIFIED and method=="DELETE" and isinstance(path,str) and re.fullmatch(re.escape(NAT)+r"[1-9][0-9]{0,8}",path):
            return body is None
        return False

    def _verify_until(self,check):
        """Read only, bounded; never submit a mutation again after a timeout."""
        for n in range(5):
            if n:time.sleep(3)
            try:
                if check():return True
            except AuthenticationError:break
            except KaonError:continue
        raise MutationUncertain("No confirmed readback; inspect the modem before retry")

    def _active_profile_snapshot(self):
        stable={}
        for p in (*MAIN,*GUEST,STEER):
            data=self._get(p)
            if not isinstance(data,dict):raise FormUnavailable("Profile snapshot unavailable")
            stable[p]={k:v for k,v in data.items() if k not in ("Status","ChannelCurrent","ChannelTarget")}
        if _bool(stable[STEER].get("Enabled")) is not True:raise FormUnavailable("Steering changed")
        if any(not _safe_key(stable[p].get("Password")) for p in (*MAIN,*GUEST,STEER)):
            raise FormUnavailable("Profile credential unavailable")
        return stable

    def change_wifi(self,band,field,wanted):
        if isinstance(field,str) and field.startswith("guest_"):return self.change_guest_wifi(band,field.removeprefix("guest_"),wanted)
        if band not in (0,1) or not self.expected_id:raise FormUnavailable("Verified configured Wi-Fi identity required")
        pref=("wifi_24","wifi_5")[band]
        with self._lock:
            self._login()
            try:
                common,dash=self._identify()
                wan=_dict(dash.get("Wan"));wifi=_dict(dash.get("Wifi"))
                profiles=[self._get(p) for p in MAIN];steer=self._get(STEER)
                state=self._wifi_state(wan,wifi,profiles,steer,_dict(dash.get("RouterStatus")).get("SoftwareVersion"))
                active=state.get("wifi_24_steering_enabled") is True
                before=None
                if active and field!="steering":raise FormUnavailable("Independent writes require steering off")
                if field=="steering" and band==0 and state.get(pref+"_steering_writable") and type(wanted) is bool:
                    if state.get(pref+"_steering_enabled")==wanted:return True
                    path=STEER;payload={"Enabled":int(wanted)}
                    if wanted:
                        a,b=profiles
                        if not isinstance(a,dict) or not isinstance(b,dict) or a.get("ModeEnabled")!="WPA2-WPA3-Personal" or b.get("ModeEnabled")!="WPA2-WPA3-Personal" or not _safe_key(a.get("Password")) or not _safe_key(b.get("Password")) or not compare_digest(a["Password"],b["Password"]):
                            raise FormUnavailable("Align both bands to compatible mixed mode and password first")
                        payload["Encryption"]="WPA2-WPA3-Personal"
                    def check():
                        back=self._get(STEER)
                        return isinstance(back,dict) and _bool(back.get("Enabled"))==wanted
                elif field=="radio" and state.get(pref+"_radio_writable") and type(wanted) is bool:
                    path=MAIN[band];payload={"Enable":int(wanted)}
                    def check():return _bool(_dict(self._get(path)).get("Enable"))==wanted
                elif field in ("ssid","password","security") and state.get(pref+"_profile_writable"):
                    path=MAIN[band];profile=profiles[band]
                    if field=="ssid" and state.get(pref+"_ssid_writable") and _safe_ssid(wanted):payload={"SSID":wanted}
                    elif field=="password" and state.get(pref+"_password_writable") and _safe_key(wanted):payload={"Password":wanted}
                    elif field=="security" and wanted in state.get(pref+"_security_options",[]):
                        if profile.get("ModeEnabled")==wanted:return True
                        if not _safe_key(profile.get("Password")):raise FormUnavailable("Current credential unavailable")
                        payload={"ModeEnabled":wanted}
                    else:raise FormUnavailable("Invalid or unverified Wi-Fi setting")
                    old_key=profile.get("Password") if field=="security" else None
                    if before is not None:
                        expected={p:dict(v) for p,v in before.items()}
                        expected[path].update(payload)
                        if band==1:expected[STEER]["SSID" if field=="ssid" else "Encryption"]=wanted
                    def check():
                        if before is not None:return self._active_profile_snapshot()==expected
                        back=_dict(self._get(path))
                        if not all(back.get(k)==v for k,v in payload.items()):return False
                        if field=="security":return _safe_key(old_key) and isinstance(back.get("Password"),str) and compare_digest(old_key,back["Password"])
                        return True
                else:raise FormUnavailable("Wi-Fi profile or setting unavailable")
                # Every tested independent state must retain other main profile
                # settings and steering state. Never log the native key.
                if field!="steering":
                    keys=("SSID","Password","ModeEnabled","Enable","RadioEnable")
                    snapshots=[{k:p[k] for k in keys if k in p} for p in profiles if isinstance(p,dict)]
                    if len(snapshots)!=2 or not all(_safe_key(p.get("Password")) for p in snapshots):raise FormUnavailable("Verified complete main profiles required")
                    expected=[dict(p) for p in snapshots];expected[band].update(payload)
                    original_check=check
                    def check():
                        if not original_check():return False
                        fresh=[self._get(p) for p in MAIN]
                        back=[{k:p[k] for k in keys if k in p} for p in fresh if isinstance(p,dict)]
                        return back==expected and _bool(_dict(self._get(STEER)).get("Enabled")) is False
                try:
                    try:self._http("PATCH",path,payload)
                    except ConnectionUnavailable:
                        # Native steering PATCH can time out after applying. Read only,
                        # never resend. The steering path stays disabled until collateral
                        # profile differences can be safely verified.
                        if field!="steering":raise
                    self._verify_until(check)
                    return True
                except KaonError:raise MutationUncertain("Wi-Fi outcome uncertain, do not repeat automatically") from None
            finally:self.close()

    def _fresh_network(self):
        _,dash=self._identify()
        if _bool(_dict(dash.get("Wan")).get("isBridge")) is not False:raise FormUnavailable("Verified router mode required")
        lan=self._get(LAN4)
        if not isinstance(lan,dict):raise FormUnavailable("Verified LAN subnet required")
        return lan.get("IPAddress"),lan.get("SubnetMask")

    def change_dmz(self,data,confirmed):
        if not DMZ_VERIFIED or confirmed is not True:raise FormUnavailable("Verified DMZ operation and confirmation required")
        with self._lock:
            self._login()
            try:
                ip,mask=self._fresh_network()
                dmz=self._get(DMZ)
                if not isinstance(dmz,dict) or not isinstance(dmz.get("DestIP"),str) or _bool(dmz.get("Enable")) is None:raise FormUnavailable("DMZ state unavailable")
                # Native disable must preserve DestIP; clearing an existing
                # destination is not acknowledged by this REST firmware.
                if not isinstance(data,dict) or type(data.get("enabled")) is not bool:raise FormUnavailable("Invalid DMZ state")
                wanted=dict(data)
                if not wanted["enabled"]:
                    if _bool(dmz["Enable"]) is False:return True
                    wanted["destination"]=dmz["DestIP"]
                try:wanted=valid_dmz(wanted,ip,mask)
                except NatError:raise FormUnavailable("Invalid DMZ destination") from None
                if not wanted["destination"]:raise FormUnavailable("Verified retained DMZ destination required")
                if _bool(dmz["Enable"])==wanted["enabled"] and dmz["DestIP"]==wanted["destination"]:return True
                try:
                    self._http("PATCH",DMZ,{"DestIP":wanted["destination"],"Enable":int(wanted["enabled"])})
                    def check():
                        back=_dict(self._get(DMZ))
                        return _bool(back.get("Enable"))==wanted["enabled"] and back.get("DestIP")==wanted["destination"]
                    self._verify_until(check);return True
                except KaonError:raise MutationUncertain("DMZ outcome uncertain; do not retry") from None
            finally:self.close()

    @staticmethod
    def _rule_stable(row):
        return {k:v for k,v in row.items() if k!="status"}

    def change_port_forward(self,action,rule):
        if not NAT_VERIFIED or action not in ("add","delete") or not isinstance(rule,dict):raise FormUnavailable("Unverified port forwarding operation")
        with self._lock:
            self._login()
            try:
                ip,mask=self._fresh_network()
                before=self._parse_forwarding(self._get(NAT))
                if before is None:raise FormUnavailable("Complete mapping list required")
                stable={r["id"]:self._rule_stable(r) for r in before}
                if action=="add":
                    try:
                        wanted=valid_rule(rule,ip,mask)
                        if overlap(before,wanted):raise NatError("Conflicting mapping")
                    except NatError:raise FormUnavailable("Invalid or conflicting mapping") from None
                    payload={"Description":wanted["description"],"Enable":1,"ExternalPort":str(wanted["external_port"]),"InternalClient":wanted["internal_client"],
                             "InternalPort":str(wanted["internal_port"]),"Protocol":wanted["protocol"],"RemoteHost":""}
                    try:
                        self._http("POST",NAT,payload)
                        def check():
                            rows=self._parse_forwarding(self._get(NAT))
                            if rows is None or len(rows)!=len(before)+1:return False
                            after={r["id"]:self._rule_stable(r) for r in rows}
                            if any(after.get(id)!=r for id,r in stable.items()):return False
                            added=[r for r in rows if r["id"] not in stable]
                            if len(added)!=1:return False
                            val=added[0]
                            return val.get("enabled") is True and val.get("origin")=="Static" and val.get("remote_host","")=="" and val.get("external_end",0) in (0,wanted["external_port"]) and all(val.get(k)==v for k,v in wanted.items())
                        self._verify_until(check);return True
                    except KaonError:raise MutationUncertain("Port forwarding creation uncertain") from None
                id=rule.get("id")
                if not isinstance(id,str) or not re.fullmatch(r"[1-9][0-9]{0,8}",id):raise FormUnavailable("Invalid mapping identity")
                old=next((r for r in before if r["id"]==id),None)
                if old is None or self._rule_stable(old)!=self._rule_stable(rule) or old.get("origin")!="Static":
                    raise FormUnavailable("Mapping changed or is not static")
                try:
                    self._http("DELETE",NAT+id)
                    def check():
                        rows=self._parse_forwarding(self._get(NAT))
                        if rows is None:return False
                        after={r["id"]:self._rule_stable(r) for r in rows}
                        return after=={k:v for k,v in stable.items() if k!=id}
                    self._verify_until(check);return True
                except KaonError:raise MutationUncertain("Port forwarding removal uncertain") from None
            finally:self.close()

    def _native_diagnostic(self,kind,target,confirmed):
        if confirmed is not True or not self.expected_id:raise FormUnavailable("Explicit confirmed diagnostic and identity required")
        try:body=diag.payload(kind,target)
        except diag.Invalid:raise FormUnavailable("Unsupported diagnostic target") from None
        if not self._lock.acquire(blocking=False):raise FormUnavailable("ONT busy")
        try:
            self._login()
            _,dash=self._identify()
            if _dict(dash.get("RouterStatus")).get("SoftwareVersion")!=VERIFIED_FIRMWARE or _bool(_dict(dash.get("Wan")).get("isBridge")) is not False:raise FormUnavailable("Verified diagnostic firmware/router required")
            lan=self._get(LAN4);interfaces=self._get(WANLIST)
            if not isinstance(lan,dict) or not diag.local_target(target,lan.get("IPAddress"),lan.get("SubnetMask")) or not isinstance(interfaces,list) or sum(isinstance(x,dict) and x.get("Name")=="wan" for x in interfaces)!=1:raise FormUnavailable("Verified lab-local diagnostic route required")
            deadline=time.monotonic()+diag.TIMEOUT;path=diag.PATHS[kind]
            def read(k):return diag.state(k,self._http("GET",diag.PATHS[k],diagnostic_deadline=deadline))
            try:
                before,text=read(kind)
                other,_=read("traceroute" if kind=="ping" else "ping")
                if before=="running" or other=="running":raise FormUnavailable("Diagnostic already running")
            except diag.Invalid:raise FormUnavailable("Unknown diagnostic state") from None
            try:
                self._http("POST",path,body,diagnostic_deadline=deadline)
                transitioned=before=="idle"
                while time.monotonic()+1<deadline:
                    time.sleep(1)
                    status,new=read(kind)
                    if status=="running" or status=="idle":transitioned=True;continue
                    if transitioned or new!=text:return diag.parse(kind,new,target)
                raise diag.Invalid("Fresh result not established")
            except (KaonError,diag.Invalid,ValueError):raise MutationUncertain("Diagnostic may have started; no automatic retry") from None
        finally:
            try:self.close()
            finally:self._lock.release()

    def ping(self,target,*,confirmed=False):return self._native_diagnostic("ping",target,confirmed)
    def traceroute(self,target,*,confirmed=False):return self._native_diagnostic("traceroute",target,confirmed)

    def system_action(self,action,confirmed):
        if confirmed is not True or action not in MAINTENANCE or not self.expected_id:raise FormUnavailable("Unverified maintenance action or confirmation required")
        with self._lock:
            self._login();submitted=False
            try:
                _,dash=self._identify()
                if _dict(dash.get("RouterStatus")).get("SoftwareVersion")!=VERIFIED_FIRMWARE or _bool(_dict(dash.get("Wan")).get("isBridge")) is not False:raise FormUnavailable("Verified routed maintenance firmware required")
                submitted=True
                self._pause_until=time.monotonic()+180
                if action=="system_reset":self._reset_pending=True
                try:
                    method,path=MAINTENANCE[action]
                    self._http(method,path,{})
                    return "accepted"
                except KaonError:return "uncertain"
            finally:
                if submitted:self._token=None
                else:self.close()
