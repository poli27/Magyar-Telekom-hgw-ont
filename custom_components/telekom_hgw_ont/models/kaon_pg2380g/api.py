"""Model-specific PG2380G private LAN pinned HTTPS client."""
from __future__ import annotations
from datetime import datetime,timezone
from hashlib import sha256
from hmac import compare_digest
from http.client import HTTPSConnection,HTTPException
from urllib.parse import urlencode
from urllib.request import Request
from http.cookiejar import CookieJar
from types import SimpleNamespace
import ipaddress,json,re,socket,ssl,threading,time
from .clients import parse_clients
from .nat import NatError,parse_mappings,valid_rule,valid_dmz,overlap
AUTH="/api/v1/auth/token";BATCH="/seBatch";COMMANDS="/commands"
T12_CHALLENGE="/api/beta/int/auth/challenge";T12_AUTH="/api/beta/int/auth/token";T12_DASH="/api/int/dashboard"
CLIENTS="Device.Hosts.Host."
NAT="Device.NAT.PortMapping."
DMZ="Device.Firewall.DMZ.1."
DMZ_DEST=DMZ+"DestIP"
DMZ_ENABLE=DMZ+"Enable"
DELETE_PREFIX="/serviceElements/"+NAT
LANMASK="Device.IP.Interface.lan.IPv4Address.lan.SubnetMask"
INFO="Device.DeviceInfo."
OPT="XPON.ONU.1.ANI.1.Transceiver.1."
PON="XPON.ONU.1.ANI.1.Status"
RADIOS=tuple("Device.WiFi.Radio.wifi"+str(i)+"." for i in range(3))
SSIDS=tuple("Device.WiFi.SSID.wlan"+str(i)+"." for i in range(3))
APS=tuple("Device.WiFi.AccessPoint.wlan"+str(i)+"." for i in range(3))
KEYS=tuple("KaonManager.X_MT_WiFiSecurity.wlan"+str(i)+"." for i in range(3))
STEERING="Device.WiFi.DataElements.Configuration.BandSteeringEnabled"
MEM=INFO+"MemoryStatus."
CLOCK="Device.Time.CurrentLocalTime"
MODE="Device.X_PRPL-COM_WANManager.WANMode"
LANIP="Device.IP.Interface.lan.IPv4Address.lan.IPAddress"
LANMAC="Device.Ethernet.Link.bridge_lan.MACAddress"
WAN4="Device.IP.Interface.wan.IPv4Address.primary.IPAddress"
WAN6="Device.IP.Interface.wan.IPv6Address.DHCP."
WAN6RA="Device.IP.Interface.wan.IPv6Address.GUA_RA."
DNS="Device.DNS.Relay.Forwarding."
WANSTATS="Device.Ethernet.Link.eth_wan.Stats."
SAFE_MODES=("WPA2-Personal","WPA3-Personal","WPA2-WPA3-Personal")
ALIAS_MAP={"Device.WiFi.Radio.wifi0":"1","Device.WiFi.Radio.wifi1":"2","Device.WiFi.Radio.wifi2":"3",
           "Device.IP.Interface.lan":"3","Device.IP.Interface.wan":"2",
           "Device.IP.Interface.lan.IPv4Address.lan":"1","Device.IP.Interface.wan.IPv4Address.primary":"1",
           "Device.IP.Interface.wan.IPv6Address.DHCP":"2","Device.IP.Interface.wan.IPv6Address.GUA_RA":"1",
           "Device.Ethernet.Link.bridge_lan":"3","Device.Ethernet.Link.eth_wan":"2"}
for _i in range(3):
    for _prefix in ("Device.WiFi.SSID.","Device.WiFi.AccessPoint.","KaonManager.X_MT_WiFiSecurity."):
        ALIAS_MAP[_prefix+"wlan"+str(_i)]=str(_i+1)
        ALIAS_MAP[_prefix+"wlan"+str(_i)+"_1"]=str(_i+4)
GUEST_SSIDS=tuple("Device.WiFi.SSID.wlan"+str(i)+"_1." for i in range(3))
GUEST_APS=tuple("Device.WiFi.AccessPoint.wlan"+str(i)+"_1." for i in range(3))
GUEST_KEYS=tuple("KaonManager.X_MT_WiFiSecurity.wlan"+str(i)+"_1." for i in range(3))
GUEST_MARKERS=("DefaultDeviceType","IsolationEnable","BridgeInterface")
GUEST_READS=tuple([p+k for p in GUEST_APS for k in ("Enable","Status","Security.ModeEnabled","Security.ModesAvailable")+GUEST_MARKERS]+[p+"SSID" for p in GUEST_SSIDS])

NETWORKS=tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
MAX_BODY=3_000_000
READ_PATHS=frozenset([INFO+x for x in ("ModelName","SerialNumber","Manufacturer","SoftwareVersion","HardwareVersion","UpTime")]+
    [CLIENTS,PON,OPT,MEM,CLOCK,MODE,LANIP,LANMAC,WAN6,WANSTATS+"BytesSent",WANSTATS+"BytesReceived",STEERING,"KaonManager.WanMode","KaonManager.SupportedWanModes"]+
    list(RADIOS)+list(SSIDS)+list(GUEST_SSIDS)+list(GUEST_READS)+
    [p+k for p in APS+GUEST_APS for k in ("Enable","Status","Security.ModeEnabled","Security.ModesAvailable")]+[WAN4,WAN6RA,DNS,INFO+"ProcessStatus.CPUUsage",NAT,LANMASK,DMZ_DEST,DMZ_ENABLE])
KEY_READS=frozenset([p+k for p in KEYS for k in ("KeyPassphrase","SAEPassphrase")]+[p+"KeyPassphrase" for p in GUEST_KEYS])
STEER_PARENT="Device.WiFi.DataElements.Configuration."
WRITE_PATHS=frozenset(list(SSIDS+GUEST_SSIDS)+list(APS+GUEST_APS)+[p+"Security." for p in APS+GUEST_APS]+[STEER_PARENT,DMZ])
MAINTENANCE={"system_reboot":"Device.Reboot()","system_reset":"Device.FactoryReset()"}

class KaonError(Exception):pass
class AuthenticationError(KaonError):pass
class CertificateError(KaonError):pass
class FormUnavailable(KaonError):pass
class MutationUncertain(KaonError):pass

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
        super().__init__(host,443,timeout=20,context=_context());self.pin=pin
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
    if v in ("1","true","True",1):return True
    if v in ("0","false","False",0):return False
    return None

def _put(out,k,v):
    if v is not None:out[k]=v

def _leaf(response,path):
    """Extract exact known alias or numeric path. Never pick an arbitrary sibling."""
    cur=response
    full=[]
    for part in path.strip(".").split("."):
        full.append(part)
        if not isinstance(cur,dict):return None
        known=ALIAS_MAP.get(".".join(full))
        if known is not None:
            numeric=cur.get(known);named=cur.get(part)
            if numeric is not None and named is not None and numeric!=named:return None
            value=numeric if numeric is not None else named
            if not isinstance(value,dict) or ("Alias" in value and value["Alias"]!=part):return None
            cur=value
        elif part in cur:
            cur=cur[part]
        else:return None
    return cur

def _safe_key(v):
    return isinstance(v,str) and 8<=len(v)<=63 and v.strip() and not re.fullmatch(r"[*xX]+",v) and all(32<=ord(c)<=126 for c in v)

def _mode_options(raw,band):
    if isinstance(raw,str):raw=[p.strip() for p in raw.split(",")]
    if not isinstance(raw,list):return []
    return [mode for mode in SAFE_MODES if mode in raw and (band!=2 or mode=="WPA3-Personal")]

def _valid_set(path,value):
    if not isinstance(value,dict):return False
    if path==DMZ:
        if set(value)!={"DestIP","Enable"} or type(value["Enable"]) is not int or value["Enable"] not in (0,1) or not isinstance(value["DestIP"],str):return False
        return (value["Enable"]==0 and value["DestIP"]=="") or private_ipv4(value["DestIP"])
    if path==STEER_PARENT:return set(value)=={"BandSteeringEnabled"} and type(value["BandSteeringEnabled"]) is int and value["BandSteeringEnabled"] in (0,1)
    if path in SSIDS+GUEST_SSIDS:return set(value)=={"SSID"} and _safe_ssid(value["SSID"])
    if path in APS+GUEST_APS:return set(value)=={"Enable"} and type(value["Enable"]) is int and value["Enable"] in (0,1)
    for i,ap in enumerate(GUEST_APS):
        if path==ap+"Security.":
            return (set(value) in ({"KeyPassphrase"},{"ModeEnabled","KeyPassphrase"}) and _safe_key(value.get("KeyPassphrase"))
                    and ("ModeEnabled" not in value or value["ModeEnabled"] in SAFE_MODES and (i!=2 or value["ModeEnabled"]=="WPA3-Personal")))
    for i,ap in enumerate(APS):
        if path==ap+"Security.":
            if not value or not set(value)<= {"ModeEnabled","KeyPassphrase","SAEPassphrase"}:return False
            mode=value.get("ModeEnabled")
            if mode is not None and (mode not in SAFE_MODES or i==2 and mode!="WPA3-Personal"):return False
            if i==2 and "KeyPassphrase" in value:return False
            for k,v in value.items():
                if k=="ModeEnabled":continue
                if k=="SAEPassphrase" and v=="" and mode in ("WPA2-Personal","WPA2-WPA3-Personal") and _safe_key(value.get("KeyPassphrase")):continue
                if not _safe_key(v):return False
            return True
    return False

def _safe_ssid(v):
    return isinstance(v,str) and bool(v.strip()) and len(v.encode("utf-8"))<=32 and all(32<=ord(c)!=127 for c in v)

class KaonClient:
    def __init__(self,host,username,password,fingerprint,expected_id=None):
        if not private_ipv4(host) or not re.fullmatch(r"[a-fA-F0-9]{64}",fingerprint or ""):
            raise CertificateError("Private IPv4 and approved fingerprint required")
        if username!="admin" or not isinstance(password,str) or not password:
            raise AuthenticationError("Administrator credentials required")
        self.host=host;self.user=username;self._password=password;self.fingerprint=fingerprint.lower()
        self.expected_id=expected_id.lower() if expected_id else None
        self._lock=threading.RLock();self._token=None;self._reset_pending=False;self._pause_until=0.0
        self._t12=False;self._cookies=CookieJar()

    def _http(self,method,path,body=None):
        nat_delete=method=="DELETE" and isinstance(path,str) and bool(re.fullmatch(re.escape(DELETE_PREFIX)+r"[1-9][0-9]{0,5}\.",path)) and body is None
        if not nat_delete and (method,path) not in (("POST",AUTH),("DELETE",AUTH),("POST",BATCH),("POST",COMMANDS)):
            raise KaonError("Unsupported API")
        if path==COMMANDS and (not isinstance(body,dict) or set(body)!={"command","commandKey","sendresp"} or body.get("command") not in MAINTENANCE.values() or body.get("commandKey")!="" or body.get("sendresp") is not True):
            raise FormUnavailable("Unverified maintenance command")
        h={"Accept":"application/json","Connection":"close","Origin":"https://"+self.host,"Referer":"https://"+self.host+"/"}
        if (method,path)==("POST",AUTH):
            if body is not None:raise KaonError("Unexpected login body")
            data=urlencode({"username":self.user,"password":self._password}).encode("utf-8")
            h["Content-Type"]="application/x-www-form-urlencoded"
        else:
            if not self._token:raise AuthenticationError("No verified session")
            h["Authorization"]="Bearer "+self._token
            h["Content-Type"]="application/json"
            data=None if nat_delete else json.dumps(body,separators=(",",":"),ensure_ascii=False).encode("utf-8")
        c=_Pinned(self.host,self.fingerprint)
        try:
            c.request(method,path,data,h)
            r=c.getresponse()
            if r.status in (401,403):raise AuthenticationError("Modem declined authorization")
            if nat_delete and r.status==204:return True
            if r.status!=(202 if path==COMMANDS else 200):raise KaonError("Unexpected modem response")
            raw=r.read(MAX_BODY+1)
            if len(raw)>MAX_BODY:raise KaonError("Response too large")
            if not raw:return None
            try:return json.loads(raw)
            except (ValueError,UnicodeError):raise KaonError("Invalid response format") from None
        except KaonError:raise
        except (OSError,HTTPException,ValueError):raise KaonError("Modem connection failed") from None
        finally:c.close()

    def _t12_request(self,method,path,body=None):
        # One pinned local origin, explicit read/auth/logout endpoints only.
        if (method,path) not in (("GET",T12_CHALLENGE),("POST",T12_AUTH),("GET",T12_DASH),("DELETE",AUTH)):
            raise FormUnavailable("Unsupported T12 operation")
        if method=="GET" and body is not None or path==T12_DASH and not self._t12:
            raise FormUnavailable("Unverified T12 session")
        h={"Accept":"application/json","Connection":"close","Origin":"https://"+self.host,"Referer":"https://"+self.host+"/login"}
        if body is not None:h["Content-Type"]="application/x-www-form-urlencoded" if path==T12_AUTH else "application/json"
        request=Request("https://"+self.host+path,data=body,headers=h,method=method)
        self._cookies.add_cookie_header(request)
        c=_Pinned(self.host,self.fingerprint)
        try:
            c.request(method,path,body,dict(request.header_items()))
            r=c.getresponse()
            self._cookies.extract_cookies(SimpleNamespace(info=lambda:r.headers),request)
            raw=r.read(MAX_BODY+1)
            if len(raw)>MAX_BODY:raise KaonError("Response too large")
            try:data=json.loads(raw)
            except (ValueError,UnicodeError):data=None
            return r.status,data
        except KaonError:raise
        except (OSError,HTTPException,ValueError):raise KaonError("Modem connection failed") from None
        finally:c.close()

    def _login_t12(self):
        self._cookies=CookieJar();self._t12=False
        status,raw=self._t12_request("GET",T12_CHALLENGE)
        if status in (401,403,404,405,501):return False
        if status!=200:raise KaonError("Unexpected challenge status")
        if raw is None or isinstance(raw,dict) and not {"challenge","expires_in"}&raw.keys():return False
        if not isinstance(raw,dict) or not re.fullmatch(r"[a-zA-Z0-9]{32}",str(raw.get("challenge",""))) or type(raw.get("expires_in")) is not int or not 0<raw["expires_in"]<=3600:
            raise KaonError("Invalid challenge response")
        transformed=sha256((raw["challenge"]+self._password).encode("utf-8")).hexdigest()
        body=urlencode({"username":self.user,"password":transformed}).encode("utf-8")
        status,answer=self._t12_request("POST",T12_AUTH,body)
        if status in (401,403):raise AuthenticationError("Modem declined authorization")
        if status!=200 or not isinstance(answer,dict) or any(type(answer.get(k)) is not int or answer[k]<=0 for k in ("expires_in","expires_noaction")):
            raise AuthenticationError("Unverified login response")
        self._t12=True
        return True

    def _login_write(self):
        self._login()
        if self._t12:
            self.close()
            raise FormUnavailable("MT-MD6-t12 login test is read-only")

    def _login(self):
        if self._reset_pending or time.monotonic()<self._pause_until:raise KaonError("Maintenance pending")
        self._token=None
        if self._login_t12():return
        raw=self._http("POST",AUTH)
        if not isinstance(raw,dict) or str(raw.get("token_type","")).lower()!="bearer":
            raise AuthenticationError("Unverified login response")
        token=raw.get("access_token")
        if not isinstance(token,str) or not re.fullmatch(r"[a-zA-Z0-9._~+/-]{8,8192}=*",token):
            raise AuthenticationError("Invalid access token")
        self._token=token

    def close(self):
        if self._t12:
            try:self._t12_request("DELETE",AUTH,b"{}")
            except KaonError:pass
            finally:self._t12=False;self._cookies=CookieJar()
        if self._token:
            try:self._http("DELETE",AUTH,{})
            except KaonError:pass
            finally:self._token=None

    def _batch(self,query,write=False,secret=False):
        if not isinstance(query,dict) or not 1<=len(query)<=32:raise KaonError("Invalid batch")
        if write:
            if any(path not in WRITE_PATHS or not _valid_set(path,value) for path,value in query.items()):raise FormUnavailable("Unverified write path or parameters")
            body={path:{"path":path,"action":"Set","parameters":value} for path,value in query.items()}
            raw=self._http("POST",BATCH,body)
            if not isinstance(raw,dict):raise MutationUncertain("No Set acknowledgement")
            for path in query:
                row=raw.get(path)
                if not isinstance(row,dict) or row.get("status")!=204 or row.get("action")!="Set" or row.get("requested_path")!=path:
                    raise MutationUncertain("Set acknowledgement unverified")
            return True
        if any(path not in (KEY_READS if secret else READ_PATHS) or value is not None for path,value in query.items()):raise KaonError("Unverified read path")
        body={path:{"path":path,"action":"Get"} for path in query}
        raw=self._http("POST",BATCH,body)
        if not isinstance(raw,dict):raise KaonError("Invalid batch response")
        out={}
        for path in query:
            row=raw.get(path)
            if not isinstance(row,dict) or row.get("status")!=200 or row.get("action")!="Get" or row.get("requested_path")!=path:continue
            response=row.get("response")
            val={} if path==NAT and response=={} else _leaf(response,path)
            if val is not None:out[path]=val
        return out

    def _get(self,paths,secret=False):
        out={}
        for offset in range(0,len(paths),32):
            out.update(self._batch({p:None for p in paths[offset:offset+32]},secret=secret))
        return out

    def _identity(self):
        if self._t12:
            status,data=self._t12_request("GET",T12_DASH)
            if status in (401,403):raise AuthenticationError("Modem declined authorization")
            router=data.get("RouterStatus") if isinstance(data,dict) else None
            if status!=200 or not isinstance(router,dict) or router.get("ModelName")!="Kaon PG2380G" or router.get("SoftwareVersion")!="MT-MD6-t12":
                raise KaonError("Not a verified PG2380G MT-MD6-t12")
            serial=router.get("SerialNumber")
            if not isinstance(serial,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{4,80}",serial):raise KaonError("Invalid device identity")
            identity=serial.lower()
            if self.expected_id is not None and not compare_digest(identity,self.expected_id):raise KaonError("Modem serial mismatch")
            out={"model":"Kaon PG2380G","vendor":"Kaon","device_id":identity,"firmware":"MT-MD6-t12","pg2380_t12":True}
            _put(out,"uptime",_number(router.get("UpTime")))
            return out
        raw=self._get([INFO+p for p in ("ModelName","Manufacturer","SerialNumber","SoftwareVersion","HardwareVersion","UpTime")])
        model=raw.get(INFO+"ModelName")
        vendor=raw.get(INFO+"Manufacturer")
        serial=raw.get(INFO+"SerialNumber")
        if model!="Kaon PG2380G" or vendor!="Kaon" or not isinstance(serial,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{4,80}",serial):
            raise KaonError("Not a verified PG2380G")
        identity=serial.lower()
        if self.expected_id is not None and not compare_digest(identity,self.expected_id):raise KaonError("Modem serial mismatch")
        out={"model":model,"vendor":vendor,"device_id":identity}
        _put(out,"firmware",_text(raw.get(INFO+"SoftwareVersion")))
        _put(out,"hardware_version",_text(raw.get(INFO+"HardwareVersion")))
        _put(out,"uptime",_number(raw.get(INFO+"UpTime")))
        return out

    def poll(self):
        with self._lock:
            self._login()
            try:
                out=self._identity()
                if self._t12:return out
                paths=list(READ_PATHS-set(INFO+k for k in ("ModelName","Manufacturer","SerialNumber","SoftwareVersion","HardwareVersion","UpTime")))
                raw=self._get(paths)
                _put(out,"pon_status",_text(raw.get(PON)))
                opt=raw.get(OPT)
                if isinstance(opt,dict):
                    for key,target in (("PONMode","pon_mode"),("VendorName","optical_vendor"),("VendorPartNumber","optical_part"),("VendorRevision","optical_revision"),("Identifier","optical_identifier"),("Connector","optical_connector")):
                        _put(out,target,_text(opt.get(key)))
                    for key,target in (("NominalBitRateUpstream","nominal_rate_up"),("NominalBitRateDownstream","nominal_rate_down")):
                        _put(out,target,_number(opt.get(key)))
                    temp=_number(opt.get("Temperature"));v=_number(opt.get("Voltage"));bias=_number(opt.get("Bias"))
                    if temp is not None and -40<=temp<=120:out["temperature"]=temp
                    if v is not None and 0<v<10000:out["voltage"]=v/1000
                    if bias is not None and 0<=bias<1000000:out["bias_current"]=bias/1000
                    for k,target in (("TxPower","tx_power"),("RxPower","rx_power")):
                        n=_number(opt.get(k))
                        if n is not None and -1000<n<300:out[target]=n/10
                mem=raw.get(MEM)
                if isinstance(mem,dict):
                    t=_number(mem.get("Total"));f=_number(mem.get("Free"))
                    _put(out,"memory_total",t);_put(out,"memory_free",f)
                    if t and f is not None and 0<=f<=t:out["memory_usage"]=round((t-f)/t*100,2)
                for k,target in ((CLOCK,"sys_time"),(MODE,"wan_mode"),("KaonManager.WanMode","wan_media"),("KaonManager.SupportedWanModes","wan_supported_media"),(LANIP,"lan_ipv4"),(LANMAC,"lan_mac")):
                    _put(out,target,_text(raw.get(k)))
                _put(out,"wan_rx_bytes",_number(raw.get(WANSTATS+"BytesReceived")))
                _put(out,"wan_tx_bytes",_number(raw.get(WANSTATS+"BytesSent")))
                _put(out,"wan_ipv4",_text(raw.get(WAN4)))
                _put(out,"cpu_usage_raw",_number(raw.get(INFO+"ProcessStatus.CPUUsage")))
                for path,target in ((WAN6,"wan_ipv6"),(WAN6RA,"wan_ipv6_ra")):
                    wan6=raw.get(path)
                    if isinstance(wan6,dict):
                        address=wan6.get("IPAddress")
                        if address not in ("::",""): _put(out,target,_text(address))
                dns=raw.get(DNS)
                if isinstance(dns,dict):
                    servers=[]
                    for row in dns.values():
                        if isinstance(row,dict) and _bool(row.get("Enable")) is True:
                            try:servers.append(str(ipaddress.ip_address(row.get("DNSServer"))))
                            except (ValueError,TypeError):pass
                    if servers:out["dns"]=", ".join(dict.fromkeys(servers))[:255]
                _put(out,"lan_mask",_text(raw.get(LANMASK)))
                rules=parse_mappings(raw.get(NAT))
                if rules is not None:
                    out["port_forward_available"]=True
                    out["port_forward_writable"]=raw.get(MODE)=="vlanmode_ppp" and bool(out.get("lan_ipv4")) and bool(out.get("lan_mask"))
                    out["port_forward_rules"]=rules
                    out["port_forward_count"]=len(rules)
                dmz_enabled=_bool(raw.get(DMZ_ENABLE));dmz_dest=raw.get(DMZ_DEST)
                if dmz_enabled is not None and isinstance(dmz_dest,str):
                    out["dmz_enabled"]=dmz_enabled
                    out["dmz_status"]="Bekapcsolva" if dmz_enabled else "Kikapcsolva"
                    out["dmz_destination"]=dmz_dest or "—"
                    out["dmz_writable"]=raw.get(MODE)=="vlanmode_ppp" and bool(out.get("lan_ipv4")) and bool(out.get("lan_mask"))
                out.update(self._wifi_state(raw))
                try:
                    clients=parse_clients(self._get([CLIENTS]).get(CLIENTS))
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

    def _wifi_state(self,raw):
        out={}
        steering=_bool(raw.get(STEERING));router=raw.get(MODE)=="vlanmode_ppp";_put(out,"wifi_24_steering_enabled",steering)
        out["wifi_24_steering_writable"]=router and steering is not None
        if steering is not None:out["wifi_24_steering"]="Bekapcsolva" if steering else "Kikapcsolva"
        for band,prefix in enumerate(("wifi_24","wifi_5","wifi_6")):
            radio=raw.get(RADIOS[band])
            if not isinstance(radio,dict) or radio.get("Alias")!="wifi"+str(band) or radio.get("OperatingFrequencyBand")!=("2.4GHz","5GHz","6GHz")[band]:continue
            for source,target in (("Status","status"),("OperatingFrequencyBand","band"),("OperatingChannelBandwidth","bandwidth"),("OperatingStandards","standard"),("SupportedStandards","supported_standards"),("PossibleChannels","possible_channels"),("ChannelsInUse","channels_in_use")):
                _put(out,prefix+"_"+target,_text(radio.get(source)))
            _put(out,prefix+"_channel",_number(radio.get("Channel")))
            _put(out,prefix+"_physical_radio_enabled",_bool(radio.get("Enable")))
            _put(out,prefix+"_radio_enabled",_bool(raw.get(APS[band]+"Enable")))
            _put(out,prefix+"_ap_status",_bool(raw.get(APS[band]+"Enable")))
            _put(out,prefix+"_auto_channel",_bool(radio.get("AutoChannelEnable")))
            _put(out,prefix+"_transmit_power",_number(radio.get("TransmitPower")))
            ssid=raw.get(SSIDS[band])
            if not isinstance(ssid,dict) or ssid.get("Alias")!="wlan"+str(band):continue
            _put(out,prefix+"_ssid",_text(ssid.get("SSID")))
            _put(out,prefix+"_ssid_status",_text(ssid.get("Status")))
            _put(out,prefix+"_bssid",_text(ssid.get("BSSID")))
            _put(out,prefix+"_security",_text(raw.get(APS[band]+"Security.ModeEnabled")))
            _put(out,prefix+"_security_value",_text(raw.get(APS[band]+"Security.ModeEnabled")))
            gp=prefix+"_guest"
            guest=raw.get(GUEST_SSIDS[band])
            if isinstance(guest,dict) and guest.get("Alias")=="wlan"+str(band)+"_1":
                _put(out,gp+"_ssid",_text(guest.get("SSID")))
            _put(out,gp+"_status",_text(raw.get(GUEST_APS[band]+"Status")))
            _put(out,gp+"_security",_text(raw.get(GUEST_APS[band]+"Security.ModeEnabled")))
            _put(out,gp+"_enabled",_bool(raw.get(GUEST_APS[band]+"Enable")))
            current=raw.get(APS[band]+"Security.ModeEnabled")
            modes=_mode_options(raw.get(APS[band]+"Security.ModesAvailable"),band)
            out[prefix+"_radio_writable"]=router and steering is False and _bool(raw.get(APS[band]+"Enable")) is not None
            out[prefix+"_profile_writable"]=router and steering is not None and current in modes and _safe_ssid(ssid.get("SSID"))
            out[prefix+"_ssid_writable"]=out[prefix+"_profile_writable"]
            out[prefix+"_password_writable"]=out[prefix+"_profile_writable"] and steering is False
            active_modes=[m for m in modes if m in ("WPA2-WPA3-Personal","WPA3-Personal")] if band!=2 and current in ("WPA2-WPA3-Personal","WPA3-Personal") else []
            out[prefix+"_security_options"]=(modes if steering is False else active_modes) if out[prefix+"_profile_writable"] else []
        out.update(self._guest_state(raw))
        return out

    def _guest_state(self,raw):
        out={}
        router=raw.get(MODE)=="vlanmode_ppp"
        for band,prefix in enumerate(("wifi_24_guest","wifi_5_guest","wifi_6_guest")):
            ap=GUEST_APS[band];ssid=raw.get(GUEST_SSIDS[band]+"SSID")
            enabled=_bool(raw.get(ap+"Enable"))
            mode=raw.get(ap+"Security.ModeEnabled")
            modes=_mode_options(raw.get(ap+"Security.ModesAvailable"),band)
            isolated=_bool(raw.get(ap+"IsolationEnable"))
            markers=(raw.get(ap+"DefaultDeviceType")=="Guest" and isolated is True
                     and raw.get(ap+"BridgeInterface")=="br-guest")
            _put(out,prefix+"_ssid",_text(ssid))
            _put(out,prefix+"_enabled",enabled)
            _put(out,prefix+"_status",_text(raw.get(ap+"Status")))
            _put(out,prefix+"_security",_text(mode))
            _put(out,prefix+"_security_value",_text(mode))
            _put(out,prefix+"_isolation",isolated)
            out[prefix+"_radio_enabled"]=enabled
            safe=router and markers and enabled is not None and _safe_ssid(ssid) and mode in modes
            out[prefix+"_radio_writable"]=safe
            out[prefix+"_profile_writable"]=safe
            out[prefix+"_security_options"]=modes if safe else []
        return out

    def change_guest_wifi(self,band,field,wanted):
        if type(band) is not int or band not in (0,1,2):raise FormUnavailable("Invalid guest Wi-Fi band")
        pref=("wifi_24_guest","wifi_5_guest","wifi_6_guest")[band]
        ap=GUEST_APS[band];ssid=GUEST_SSIDS[band];key=GUEST_KEYS[band]+"KeyPassphrase"
        with self._lock:
            self._login_write()
            try:
                self._identity()
                paths=[MODE]+[p for p in GUEST_READS if p.startswith(ap) or p==ssid+"SSID"]
                raw=self._get(paths)
                state=self._guest_state(raw)
                if state.get(pref+"_profile_writable") is not True:raise FormUnavailable("Verified isolated guest profile required")
                mode=state.get(pref+"_security_value")
                check={}
                secret=None
                if field=="radio" and type(wanted) is bool:
                    path=ap;params={"Enable":int(wanted)};check={ap+"Enable":int(wanted)}
                elif field=="ssid" and _safe_ssid(wanted):
                    path=ssid;params={"SSID":wanted};check={ssid+"SSID":wanted}
                elif field in ("security","password"):
                    path=ap+"Security."
                    if field=="security":
                        if wanted not in state[pref+"_security_options"]:raise FormUnavailable("Guest mode unsupported")
                        if wanted==mode:return True
                        secret=self._get([key],secret=True).get(key)
                        params={"ModeEnabled":wanted,"KeyPassphrase":secret}
                        check={ap+"Security.ModeEnabled":wanted}
                    else:
                        secret=wanted;params={"KeyPassphrase":secret};check={ap+"Security.ModeEnabled":mode}
                    if not _safe_key(secret):raise FormUnavailable("Valid guest credential required")
                else:raise FormUnavailable("Invalid guest WLAN setting")
                try:
                    self._batch({path:params},write=True)
                    time.sleep(0.5)
                    actual=self._get(paths)
                    if self._guest_state(actual).get(pref+"_profile_writable") is not True:raise MutationUncertain("Guest isolation or profile unavailable")
                    for k,v in check.items():
                        if k.endswith("Enable"):
                            if _bool(actual.get(k)) is not bool(v):raise MutationUncertain("Guest state mismatch")
                        elif actual.get(k)!=v:raise MutationUncertain("Guest state mismatch")
                    if secret is not None:
                        a=self._get([key],secret=True).get(key)
                        if not isinstance(a,str) or not compare_digest(a,secret):raise MutationUncertain("Guest credential mismatch")
                    return True
                except KaonError:raise MutationUncertain("Guest Wi-Fi save outcome uncertain; do not retry") from None
            finally:self.close()

    def _fresh_wifi(self):
        paths=[MODE,STEERING]+list(RADIOS)+list(SSIDS)+[p+k for p in APS for k in ("Enable","Security.ModeEnabled","Security.ModesAvailable")]
        return self._get(paths)

    def _current_key(self,band,mode):
        p=KEYS[band]+"KeyPassphrase";s=KEYS[band]+"SAEPassphrase"
        values=self._get([s] if mode=="WPA3-Personal" else [p,s] if mode=="WPA2-WPA3-Personal" else [p],secret=True)
        a=values.get(p);b=values.get(s)
        a=a if _safe_key(a) else None;b=b if _safe_key(b) else None
        if mode=="WPA3-Personal":return b
        if mode=="WPA2-Personal":return a
        if mode=="WPA2-WPA3-Personal":
            if a and b and not compare_digest(a,b):return None
            return b or a
        return None

    def _active_steering_snapshot(self):
        """Stable exact profile fields; credentials stay in local request memory."""
        paths=[STEERING,MODE,*SSIDS,*GUEST_SSIDS]+[p+k for p in APS+GUEST_APS for k in ("Enable","Security.ModeEnabled")]+[p+k for p in GUEST_APS for k in GUEST_MARKERS]
        got=self._get(paths)
        for p in SSIDS+GUEST_SSIDS:
            val=got.get(p)
            if not isinstance(val,dict) or not _safe_ssid(val.get("SSID")):raise FormUnavailable("Profile snapshot unavailable")
            got[p]=val["SSID"]
        secret_paths=[p+k for p in KEYS for k in ("KeyPassphrase","SAEPassphrase")]+[p+"KeyPassphrase" for p in GUEST_KEYS]
        secrets=self._get(secret_paths,secret=True)
        if any(p not in got for p in paths) or any(p not in secrets or not isinstance(secrets[p],str) for p in secret_paths):
            raise FormUnavailable("Profile snapshot unavailable")
        got.update(secrets)
        return got

    def change_wifi(self,band,field,wanted):
        if isinstance(field,str) and field.startswith("guest_"):return self.change_guest_wifi(band,field.removeprefix("guest_"),wanted)
        if band not in (0,1,2):raise FormUnavailable("Invalid Wi-Fi band")
        pref=("wifi_24","wifi_5","wifi_6")[band]
        with self._lock:
            self._login_write()
            try:
                self._identity()
                raw=self._fresh_wifi()
                state=self._wifi_state(raw)
                active=state.get("wifi_24_steering_enabled") is True
                before=None
                if active and field in ("ssid","security"):
                    before=self._active_steering_snapshot()
                    if _bool(before.get(STEERING)) is not True:raise FormUnavailable("Steering changed")
                if band==0 and field=="steering" and state.get(pref+"_steering_writable") and type(wanted) is bool:
                    path=STEER_PARENT;params={"BandSteeringEnabled":int(wanted)}
                    check={STEERING:wanted}
                    if state.get(pref+"_steering_enabled")==wanted:return True
                    # Steering changes several AP profiles; do not merge
                    # incompatible key/security or differing names silently.
                    if wanted:
                        first=state.get("wifi_24_security_value");second=state.get("wifi_5_security_value")
                        if first!=second or first not in SAFE_MODES:raise FormUnavailable("Compatible Wi-Fi profiles required")
                        keya=self._current_key(0,first);keyb=self._current_key(1,second)
                        if not keya or not keyb or not compare_digest(keya,keyb):raise FormUnavailable("Compatible Wi-Fi credentials required")
                elif field=="radio" and state.get(pref+"_radio_writable") and type(wanted) is bool:
                    path=APS[band];params={"Enable":int(wanted)};check={path+"Enable":wanted}
                elif field=="ssid" and state.get(pref+"_profile_writable") and _safe_ssid(wanted):
                    path=SSIDS[band];params={"SSID":wanted};check={path:wanted}
                elif field in ("security","password") and state.get(pref+"_profile_writable") and (field!="password" or state.get(pref+"_password_writable")):
                    path=APS[band]+"Security."
                    current=state.get(pref+"_security_value")
                    mode=wanted if field=="security" else current
                    if mode not in state.get(pref+"_security_options",[]):raise FormUnavailable("Security unsupported")
                    if field=="security":
                        if mode==current:return True
                        key=self._current_key(band,current)
                    else:key=wanted
                    if not _safe_key(key):raise FormUnavailable("Valid current or new key required")
                    params={}
                    if field=="security":params["ModeEnabled"]=mode
                    if mode in ("WPA2-Personal","WPA2-WPA3-Personal"):
                        params["KeyPassphrase"]=key
                        if field=="security":params["SAEPassphrase"]=""
                        elif mode=="WPA2-WPA3-Personal":
                            # Native mixed-mode default has blank SAE. Preserve
                            # that semantics; if a real separate SAE key exists,
                            # ensure both advertised credentials are updated.
                            both=self._get([KEYS[band]+"KeyPassphrase",KEYS[band]+"SAEPassphrase"],secret=True)
                            prior_psk=both.get(KEYS[band]+"KeyPassphrase")
                            prior_sae=both.get(KEYS[band]+"SAEPassphrase")
                            if prior_sae not in (None,""):
                                if not _safe_key(prior_sae) or not _safe_key(prior_psk) or not compare_digest(prior_sae,prior_psk):raise FormUnavailable("Mixed credentials differ")
                                params["SAEPassphrase"]=key
                    elif mode=="WPA3-Personal":params["SAEPassphrase"]=key
                    check={path+"ModeEnabled":mode}
                else:raise FormUnavailable("Wi-Fi profile or setting unavailable")
                try:
                    self._batch({path:params},write=True)
                    time.sleep(0.5)
                    values=self._get(list(check))
                    for p,target in check.items():
                        actual=values.get(p)
                        if p in SSIDS:actual=actual.get("SSID") if isinstance(actual,dict) else None
                        if isinstance(target,bool):actual=_bool(actual)
                        if actual!=target:raise MutationUncertain("Readback mismatch")
                    if field in ("security","password"):
                        key_paths=[KEYS[band]+name for name in params if name in ("KeyPassphrase","SAEPassphrase")]
                        back=self._get(key_paths,secret=True)
                        if any(not isinstance(back.get(p),str) or not compare_digest(back[p],params[p.rsplit(".",1)[-1]]) for p in key_paths):
                            raise MutationUncertain("Wi-Fi credential readback mismatch")
                    if before is not None:
                        expected=dict(before)
                        if field=="ssid":expected[path]=wanted
                        else:
                            expected[path+"ModeEnabled"]=mode
                            for name,v in params.items():
                                if name in ("KeyPassphrase","SAEPassphrase"):expected[KEYS[band]+name]=v
                        if self._active_steering_snapshot()!=expected:raise MutationUncertain("Independent profile or steering readback mismatch")
                    return True
                except KaonError:raise MutationUncertain("Wi-Fi save outcome uncertain; do not retry") from None
            finally:self.close()

    def system_action(self,action,confirmed):
        if confirmed is not True or action not in MAINTENANCE:raise FormUnavailable("Unverified maintenance action or confirmation required")
        with self._lock:
            self._login_write();submitted=False
            try:
                self._identity()
                command=MAINTENANCE[action]
                submitted=True
                self._pause_until=time.monotonic()+180
                if action=="system_reset":self._reset_pending=True
                try:
                    raw=self._http("POST",COMMANDS,{"command":command,"commandKey":"","sendresp":True})
                    return "accepted" if isinstance(raw,list) and len(raw)==1 and isinstance(raw[0],dict) and raw[0].get("executed")==command and isinstance(raw[0].get("outputArgs"),dict) and command.removeprefix("Device.").removesuffix("()") in raw[0]["outputArgs"] else "uncertain"
                except KaonError:return "uncertain"
            finally:
                # The command may have begun resetting credentials and network;
                # no follow-up HTTP requests after submission.
                if submitted:self._token=None
                else:self.close()

    def change_port_forward(self,action,rule):
        if action not in ("add","delete") or not isinstance(rule,dict):raise FormUnavailable("Unsupported mapping operation")
        with self._lock:
            self._login_write()
            try:
                self._identity()
                raw=self._get([MODE,LANIP,LANMASK,NAT])
                if raw.get(MODE)!="vlanmode_ppp":raise FormUnavailable("Verified PPP router mode required")
                rows=parse_mappings(raw.get(NAT))
                if rows is None:raise FormUnavailable("Mapping list unavailable")
                if action=="add":
                    try:
                        wanted=valid_rule(rule,raw.get(LANIP),raw.get(LANMASK))
                        if overlap(rows,wanted):raise NatError("Port overlaps existing rule")
                    except NatError:raise FormUnavailable("Invalid or conflicting rule") from None
                    params={"Enable":1,"Description":wanted["description"],"ExternalPort":str(wanted["external_port"]),
                            "InternalClient":wanted["internal_client"],"InternalPort":str(wanted["internal_port"]),
                            "Protocol":wanted["protocol"],"Interface":"IP.Interface.2.","RemoteHost":""}
                    payload={NAT:{"path":NAT,"action":"Add","parameters":params}}
                    try:
                        result=self._http("POST",BATCH,payload)
                        row=result.get(NAT) if isinstance(result,dict) else None
                        if not isinstance(row,dict) or row.get("action")!="Add" or row.get("status")!=201 or row.get("requested_path")!=NAT:
                            raise MutationUncertain("No Add acknowledgement")
                        res=row.get("response")
                        if not isinstance(res,dict):raise MutationUncertain("Missing Add identity")
                        path=res.get("path")
                        match=re.fullmatch(re.escape(NAT)+r"([1-9][0-9]{0,5})\.",path or "")
                        if not match:raise MutationUncertain("Unexpected added path")
                        id=match.group(1)
                        if any(r["id"]==id for r in rows) or not isinstance(res.get("uniqueKeys"),dict) or res["uniqueKeys"].get("Alias")!="cpe-PortMapping-"+id:
                            raise MutationUncertain("Unverified added rule identity")
                        back=parse_mappings(self._get([NAT]).get(NAT))
                        if back is None:raise MutationUncertain("Mapping readback unavailable")
                        match_rule=next((r for r in back if r["id"]==id),None)
                        if not match_rule or match_rule.get("enabled") is not True or match_rule.get("interface")!="IP.Interface.2." or match_rule.get("origin")!="Static" or match_rule.get("remote_host","")!="" or any(match_rule.get(k)!=v for k,v in wanted.items()):
                            raise MutationUncertain("Mapping configuration readback mismatch")
                        return True
                    except KaonError:raise MutationUncertain("Mapping creation uncertain; do not retry") from None
                id=rule.get("id")
                if not isinstance(id,str) or not re.fullmatch(r"[1-9][0-9]{0,5}",id):
                    raise FormUnavailable("Unverified mapping ID")
                current=next((r for r in rows if r["id"]==id),None)
                if current is None or current!=rule or current.get("origin")!="Static":
                    raise FormUnavailable("Mapping changed or is not a static mapping")
                try:
                    if self._http("DELETE",DELETE_PREFIX+id+".") is not True:raise MutationUncertain("No delete acknowledgement")
                    back=parse_mappings(self._get([NAT]).get(NAT))
                    if back is None or any(r["id"]==id for r in back):raise MutationUncertain("Mapping deletion not verified")
                    return True
                except KaonError:raise MutationUncertain("Mapping deletion uncertain; do not retry") from None
            finally:self.close()

    def change_dmz(self,data,confirmed):
        if confirmed is not True:raise FormUnavailable("DMZ requires explicit confirmation")
        with self._lock:
            self._login_write()
            try:
                self._identity()
                raw=self._get([MODE,LANIP,LANMASK,DMZ_DEST,DMZ_ENABLE])
                if raw.get(MODE)!="vlanmode_ppp" or _bool(raw.get(DMZ_ENABLE)) is None or not isinstance(raw.get(DMZ_DEST),str):
                    raise FormUnavailable("Verified PPP router mode and DMZ state required")
                try:wanted=valid_dmz(data,raw.get(LANIP),raw.get(LANMASK))
                except NatError:raise FormUnavailable("Invalid DMZ destination") from None
                if _bool(raw.get(DMZ_ENABLE))==wanted["enabled"] and raw.get(DMZ_DEST)==wanted["destination"]:return True
                try:
                    self._batch({DMZ:{"DestIP":wanted["destination"],"Enable":int(wanted["enabled"])}},write=True)
                    back=self._get([DMZ_DEST,DMZ_ENABLE])
                    if _bool(back.get(DMZ_ENABLE))!=wanted["enabled"] or back.get(DMZ_DEST)!=wanted["destination"]:
                        raise MutationUncertain("DMZ state not verified")
                    return True
                except KaonError:raise MutationUncertain("DMZ outcome uncertain; do not retry") from None
            finally:self.close()
