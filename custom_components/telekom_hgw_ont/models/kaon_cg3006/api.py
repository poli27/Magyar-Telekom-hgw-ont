"""Model-specific CG3006 pinned WebSocket API; no general-purpose UBUS exposure."""
from __future__ import annotations
from datetime import datetime,timezone
from hashlib import sha256
from hmac import compare_digest
import json,re,threading,time
from .transport import WebSocket,TransportError,private_ipv4,discover
from .wifi import main_profile,bridge_off,valid_key,valid_ssid,encrypt_key,decrypt_key,WifiError,SAFE_MODES
from .clients import parse_clients
from .parser import parse_info,parse_system,parse_startup,parse_interface,parse_network,parse_wifi,parse_channels,summarize_channels,parse_modem_status,parse_board,parse_devices

class KaonError(Exception):pass
class AuthenticationError(KaonError):pass
class CertificateError(KaonError):pass
class FormUnavailable(KaonError):pass
class MutationUncertain(KaonError):pass

def discover_fingerprint(host):
    try:return discover(host)
    except TransportError:raise CertificateError("Unable to verify both modem ports") from None

READS=frozenset({("modem","get_info"),("modem","get_status"),("modem","get_startup"),
                ("modem","get_downstream"),("modem","get_upstream"),("system","info"),
                ("network.interface.wan","status"),("system","board"),("network.interface","dump"),("network.device","status"),("webdevice.bridge","status"),("webdevice.dhcp","get_devices"),("uci","get")})
CREDENTIAL=("webdevice.webcredential","get")
WRITES=frozenset({("uci","set"),("uci","commit"),("bcmwifi","wifi"),("bcmwifi","bandsteering")})
MAINTENANCE={"system_reboot":("webdevice.software","reboot"),"system_reset":("webdevice.software","factory")}

def _valid_uci_read(args):
    if not isinstance(args,dict) or args.get("config")!="wireless":return False
    t=args.get("type");section=args.get("section")
    if t=="wifi-iface" and section is None:return set(args)=={"config","type"}
    if not isinstance(section,str) or set(args)!={"config","type","section"}:return False
    return (t=="wifi-iface" and bool(re.fullmatch(r"default_radio[01]|radio[01]_[1-4]|easymesh_bh",section))) or (t=="wifi-device" and section in ("radio0","radio1"))

def _valid_write(pair,args):
    if not isinstance(args,dict):return False
    if pair==("uci","commit"):return args=={"config":"wireless"}
    if pair==("bcmwifi","wifi"):return args=={}
    if pair==("bcmwifi","bandsteering"):return set(args)=={"enable"} and args["enable"] in ("0","1")
    if pair==("uci","set"):
        if set(args)!={"config","type","section","values"} or args["config"]!="wireless":return False
        section=args["section"];values=args["values"]
        if args["type"]=="wifi-device":
            return section in ("radio0","radio1") and values=={"disabled":"0"}
        if args["type"]!="wifi-iface" or section not in ("default_radio0","default_radio1") or not isinstance(values,dict):return False
        if set(values)!={"ssid","key","encryption"}:return False
        try:return valid_ssid(values["ssid"]) and values["encryption"] in SAFE_MODES and valid_key(decrypt_key(values["key"]))
        except WifiError:return False
    return pair in MAINTENANCE.values() and args=={}

def _hash(value):return sha256(value.encode("utf-8")).hexdigest()

class KaonClient:
    def __init__(self,host,username,password,fingerprint,expected_id=None,expected_mac=None,expected_serial=None):
        if not private_ipv4(host) or not re.fullmatch(r"[a-fA-F0-9]{64}",fingerprint or ""):
            raise CertificateError("Private IPv4 and approved fingerprint required")
        if username!="admin" or not isinstance(password,str) or not password:
            raise AuthenticationError("Administrator credentials required")
        self.host=host;self.user=username;self._password=password;self.fingerprint=fingerprint.lower()
        self.expected_id=expected_id.lower() if expected_id else None
        self.expected_mac=expected_mac.lower().replace(":","") if expected_mac else None
        self.expected_serial=expected_serial if expected_serial else None
        self._lock=threading.RLock()
        self._ws=None;self._id=0;self._authenticated=False
        self._reset_pending=False;self._pause_until=0.0

    def close(self):
        if self._ws:self._ws.close()
        self._ws=None;self._authenticated=False;self._id=0

    def _rpc(self,method,params):
        if method not in ("CMD_AUTH","CMD_UBUS_CALL") or not self._ws:
            raise KaonError("Unsupported modem operation")
        self._id+=1;identifier=self._id
        try:reply=self._ws.request({"jsonrpc":"2.0","id":identifier,"method":method,"params":params})
        except TransportError:
            self.close()
            raise KaonError("Modem response unavailable") from None
        if not isinstance(reply,dict) or reply.get("id")!=identifier or reply.get("error") not in (None,False) or not isinstance(reply.get("result"),list):
            raise KaonError("Invalid modem RPC response")
        return reply["result"]

    def _ubus(self,path,method,args=None,*,auth_stage=False,write=False):
        pair=(path,method)
        if auth_stage:
            if self._authenticated or pair!=CREDENTIAL or args is not None:raise AuthenticationError("Invalid authentication stage")
        elif not self._authenticated:raise AuthenticationError("No verified admin session")
        elif write:
            if pair not in WRITES and pair not in MAINTENANCE.values() or not _valid_write(pair,args):raise FormUnavailable("Unverified write method or payload")
        elif pair not in READS:raise KaonError("Unverified read method")
        elif pair==("uci","get"):
            if not _valid_uci_read(args):raise KaonError("Unverified wireless read")
        elif pair==("network.device","status"):
            if args!={}:raise KaonError("Invalid network device read")
        elif args is not None:raise KaonError("Unexpected read argument")
        params={"MINK_SERVICE_ID":47,"MINK_DTYPE":"sysagentd","PT_OWRT_UBUS_PATH":path,
                "PT_OWRT_UBUS_METHOD":method,"MINK_TIMEOUT":30000}
        if args is not None:
            params["PT_OWRT_UBUS_ARG"]=json.dumps(args,separators=(",",":"),ensure_ascii=False)
        result=self._rpc("CMD_UBUS_CALL",params)
        if write and pair in (("uci","set"),("uci","commit")):
            # Native UCI mutation returns exact echo records rather than JSON result.
            # Verify path, method and JSON arguments; a commit without this echo is uncertain.
            echo={}
            for item in result:
                if isinstance(item,dict):echo.update(item)
            try:
                if echo.get("PT_MINK_DTYPE")!="sysagentd" or echo.get("PT_MINK_DID")!="ag01" or echo.get("PT_OWRT_UBUS_PATH")!=path or echo.get("PT_OWRT_UBUS_METHOD")!=method or json.loads(echo.get("PT_OWRT_UBUS_ARG",""))!=args:
                    raise ValueError()
                return {"status":"ok"}
            except (TypeError,ValueError):
                raise MutationUncertain("UCI response not verified") from None
        try:
            raw=result[2]["PT_OWRT_UBUS_RESULT"]
            if not isinstance(raw,str):raise ValueError()
            decoded=json.loads(raw)
            if not isinstance(decoded,(dict,list)):raise ValueError()
            return decoded
        except (IndexError,KeyError,ValueError,TypeError):
            raise KaonError("Invalid UBUS response") from None

    def _login(self):
        if self._reset_pending or time.monotonic()<self._pause_until:
            raise KaonError("Maintenance pending")
        self.close()
        try:
            if not compare_digest(discover_fingerprint(self.host),self.fingerprint):
                raise CertificateError("Modem certificate changed")
            self._ws=WebSocket(self.host,self.fingerprint)
            hashed=_hash(self._password)
            result=self._rpc("CMD_AUTH",{"MINK_SERVICE_ID":47,"MINK_DTYPE":"sysagentd","MINK_CREDENTIALS":"admin:"+hashed})
            if result!=[{"id":1}]:raise AuthenticationError("Modem declined administrator authentication")
            credential=self._ubus(*CREDENTIAL,auth_stage=True)
            if not isinstance(credential,dict) or credential.get("currentid")!="admin":
                raise AuthenticationError("Not an administrator session")
            returned=credential.pop("currentpassword",None)
            if not isinstance(returned,str) or not (compare_digest(_hash(returned),hashed) or compare_digest(returned.encode("utf-8"),hashed.encode("ascii"))):
                raise AuthenticationError("Invalid administrator credentials")
            # Returned currentpassword never enters the coordinator, diagnostics,
            # logs, or any persistent object.
            self._authenticated=True
        except TransportError:
            self.close()
            raise KaonError("Modem session unavailable") from None
        except KaonError:
            self.close()
            raise

    def _identity(self,require_ready=False):
        board=self._ubus("system","board");cm=self._ubus("modem","get_info")
        if not isinstance(board,dict) or not isinstance(cm,dict):raise KaonError("No verified modem identity")
        hostname=board.get("hostname")
        if board.get("model")!="Kaonmedia CG3000T" or board.get("board_name")!="kaon,cg3000t" or not isinstance(hostname,str) or not re.fullmatch(r"CG3006-[0-9A-Fa-f]{6}",hostname):
            raise KaonError("Not a verified CG3006")
        identifier=hostname.lower()
        if self.expected_id is not None and not compare_digest(self.expected_id,identifier):
            raise KaonError("Modem identity has changed")
        cls=cm.get("class");mac=cm.get("mac");serial=cm.get("serial")
        if cls not in ("CG3006",None,"","Unknown"):
            raise KaonError("Different modem class")
        ready=(cls=="CG3006" and isinstance(mac,str) and bool(re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}|[a-fA-F0-9]{12}",mac))
               and mac.replace(":","")!="000000000000" and isinstance(serial,str) and bool(re.fullmatch(r"[a-zA-Z0-9_-]{4,80}",serial)))
        if ready:
            normalized=mac.lower().replace(":","")
            if not normalized.endswith(identifier.split("-")[-1]) or (self.expected_mac is not None and not compare_digest(self.expected_mac,normalized)) or (self.expected_serial is not None and not compare_digest(self.expected_serial,serial)):
                raise KaonError("CM serial or MAC does not match configured modem")
            self.expected_mac=normalized;self.expected_serial=serial
        if require_ready and not ready:raise FormUnavailable("CM identity not initialized")
        out={"model":"CG3006","device_id":identifier,"identity_ready":ready}
        out.update(parse_board(board));out.update(parse_info(cm))
        return out

    def _optional(self,path,method,args=None):
        try:return self._ubus(path,method,args)
        except KaonError:return None

    def _wireless(self):
        ifaces=self._optional("uci","get",{"config":"wireless","type":"wifi-iface"})
        radios=[self._optional("uci","get",{"config":"wireless","type":"wifi-device","section":"radio"+str(b)}) for b in (0,1)]
        bridge=self._optional("webdevice.bridge","status")
        return ifaces,radios,bridge

    def poll(self):
        with self._lock:
            self._login()
            try:
                out=self._identity()
                for path,method,parser in (("system","info",parse_system),("modem","get_status",parse_modem_status),
                                            ("modem","get_startup",parse_startup),("network.interface.wan","status",lambda r:parse_interface(r,"wan")),
                                            ("network.interface","dump",parse_network)):
                    out.update(parser(self._optional(path,method)))
                ds=parse_channels(self._optional("modem","get_downstream"));us=parse_channels(self._optional("modem","get_upstream"),True)
                if ds is not None or us is not None:
                    totals=summarize_channels(ds or [],us or [])
                    if ds is None:
                        for k in ("downstream_channels","ds30_channels","ds31_channels","ds_power_min","ds_power_max","snr_min","snr_max","ds30_table","ds31_table"):totals.pop(k,None)
                    if us is None:
                        for k in ("upstream_channels","us_power_min","us_power_max","us_table"):totals.pop(k,None)
                    out.update(totals)
                    if ds is not None:
                        for k in ("unerrored","corrected","uncorrectable"):
                            values=[r[k] for r in ds if r.get("locked") and r.get(k) is not None]
                            if values:out["ds_"+k]=sum(values)
                dev=self._optional("network.device","status",{})
                if isinstance(dev,dict):out["interfaces"]=parse_devices(dev)
                ifaces,radios,bridge=self._wireless()
                out.update(parse_wifi(ifaces,radios))
                out.update(self._wifi_controls(ifaces,radios,bridge,out["identity_ready"]))
                try:
                    if not out["identity_ready"]:raise ValueError("CM identity not ready")
                    clients=parse_clients(self._ubus("webdevice.dhcp","get_devices"))
                except AuthenticationError:raise
                except (KaonError,ValueError):
                    out["client_list_status"]="unavailable"
                else:
                    out["client_list_status"]="available"
                    out["connected_clients"]=clients
                    # Lease list has no validated activity fields.
                out["last_success"]=datetime.now(timezone.utc)
                return out
            finally:self.close()

    def _wifi_controls(self,ifaces,radios,bridge,ready):
        out={}
        if isinstance(bridge,dict) and isinstance(bridge.get("result"),dict):
            row=bridge["result"].get("bridge")
            if isinstance(row,dict) and row.get("status") in ("off","on"):out["bridge_status"]=row["status"]
        allow=ready and bridge_off(bridge)
        r0=radios[0].get("values") if len(radios)>0 and isinstance(radios[0],dict) else None
        r1=radios[1].get("values") if len(radios)>1 and isinstance(radios[1],dict) else None
        steer=r0.get("bandsteering") if isinstance(r0,dict) else None
        coherent=steer in ("0","1") and isinstance(r1,dict) and r1.get("bandsteering")==steer
        out["wifi_24_steering_writable"]=allow and coherent
        for b,prefix in ((0,"wifi_24"),(1,"wifi_5")):
            row=main_profile(ifaces,b)
            valid=False
            if row and row.get("encryption") in SAFE_MODES and valid_ssid(row.get("ssid")):
                try:valid=valid_key(decrypt_key(row.get("key")))
                except WifiError:pass
            out[prefix+"_profile_writable"]=allow and coherent and steer=="0" and valid
            out[prefix+"_security_options"]=list(SAFE_MODES) if out[prefix+"_profile_writable"] else []
            out[prefix+"_radio_writable"]=False
        return out

    @staticmethod
    def _same_profiles(before,after):
        for i in (0,1):
            a=main_profile(before,i);b=main_profile(after,i)
            if not a or not b or a.get("ssid")!=b.get("ssid") or a.get("encryption")!=b.get("encryption"):return False
            try:
                if not compare_digest(decrypt_key(a.get("key")),decrypt_key(b.get("key"))):return False
            except WifiError:return False
        return True

    def _apply(self):
        if self._ubus("uci","commit",{"config":"wireless"},write=True).get("status")!="ok":
            raise MutationUncertain("Commit not verified")
        reply=self._ubus("bcmwifi","wifi",{},write=True)
        if not isinstance(reply,dict) or reply.get("status")!="ok":
            raise MutationUncertain("Wi-Fi apply not verified")

    def change_wifi(self,band,field,wanted):
        if band not in (0,1):raise FormUnavailable("Invalid Wi-Fi band")
        pref="wifi_24" if band==0 else "wifi_5"
        with self._lock:
            self._login()
            try:
                identity=self._identity(True)
                ifaces,radios,bridge=self._wireless()
                state=self._wifi_controls(ifaces,radios,bridge,True)
                if field=="steering" and band==0 and state.get(pref+"_steering_writable") and type(wanted) is bool:
                    flag="1" if wanted else "0"
                    old=radios[0]["values"]["bandsteering"]
                    if old==flag:return True
                    if wanted:
                        # Native steering combines profiles. Do not silently merge
                        # different credentials/encryption modes.
                        p0=main_profile(ifaces,0);p1=main_profile(ifaces,1)
                        if not p0 or not p1 or p0.get("encryption")!=p1.get("encryption") or p0.get("encryption") not in SAFE_MODES:
                            raise FormUnavailable("Wi-Fi profiles must use compatible encryption")
                        try:
                            if not compare_digest(decrypt_key(p0.get("key")),decrypt_key(p1.get("key"))):raise FormUnavailable("Wi-Fi profiles must share a valid key")
                        except WifiError:raise FormUnavailable("Wi-Fi credential not verified") from None
                        if len(radios)!=2 or any(r["values"].get("disabled") not in ("0","1") for r in radios):
                            raise FormUnavailable("Radio state unknown")
                        disabled=[i for i,r in enumerate(radios) if r["values"]["disabled"]=="1"]
                        if disabled and (identity.get("cm_software_version")!="1.01.41" or
                                any(r["values"].get("band")!=band_name for r,band_name in zip(radios,("2g","5g")))):
                            raise FormUnavailable("Radio control not verified")
                    try:
                        if wanted and disabled:
                            for i in disabled:
                                payload={"config":"wireless","type":"wifi-device","section":"radio"+str(i),"values":{"disabled":"0"}}
                                ack=self._ubus("uci","set",payload,write=True)
                                if not isinstance(ack,dict) or ack.get("status")!="ok":raise MutationUncertain("Radio not acknowledged")
                            self._apply()
                            time.sleep(.5)
                            updated,devices,mode=self._wireless()
                            if (not bridge_off(mode) or len(devices)!=2 or any(not isinstance(r,dict) or not isinstance(r.get("values"),dict)
                                    or r["values"].get("disabled")!="0" or r["values"].get("bandsteering")!="0" for r in devices)
                                    or not self._same_profiles(ifaces,updated)):
                                raise MutationUncertain("Radio verification failed")
                        reply=self._ubus("bcmwifi","bandsteering",{"enable":flag},write=True)
                        if not isinstance(reply,dict) or reply.get("status")!="ok" or str(reply.get("bandsteering"))!=flag:
                            raise MutationUncertain("Steering command unverified")
                        reply=self._ubus("bcmwifi","wifi",{},write=True)
                        if not isinstance(reply,dict) or reply.get("status")!="ok":raise MutationUncertain("Wi-Fi apply unverified")
                        time.sleep(0.5)
                        back_ifaces,back_radios,_=self._wireless()
                        if len(back_radios)!=2 or any(not isinstance(r,dict) or not isinstance(r.get("values"),dict)
                                or r["values"].get("bandsteering")!=flag or (wanted and r["values"].get("disabled")!="0") for r in back_radios):
                            raise MutationUncertain("Steering readback unverified")
                        if wanted:
                            a=main_profile(back_ifaces,0);b=main_profile(back_ifaces,1)
                            if not a or not b or not valid_ssid(a.get("ssid")) or a.get("ssid")!=b.get("ssid"):
                                raise MutationUncertain("Merged SSIDs not verified")
                            for profile in (a,b):
                                if profile.get("encryption")!=p0.get("encryption"):raise MutationUncertain("Encryption changed")
                                try:
                                    if not compare_digest(decrypt_key(profile.get("key")),decrypt_key(p0.get("key"))):
                                        raise MutationUncertain("Profile changed")
                                except WifiError:raise MutationUncertain("Profile unverified") from None
                        return True
                    except KaonError:raise MutationUncertain("Steering save uncertain; do not retry") from None
                if field not in ("ssid","password","security") or not state.get(pref+"_profile_writable"):
                    raise FormUnavailable("Wi-Fi profile unavailable")
                row=main_profile(ifaces,band)
                try:key=decrypt_key(row.get("key"))
                except WifiError:raise FormUnavailable("No verified current key") from None
                ssid=row["ssid"];mode=row["encryption"]
                if field=="ssid" and valid_ssid(wanted):ssid=wanted
                elif field=="password" and valid_key(wanted):key=wanted
                elif field=="security" and wanted in SAFE_MODES:mode=wanted
                else:raise FormUnavailable("Invalid Wi-Fi setting")
                payload={"config":"wireless","type":"wifi-iface","section":"default_radio"+str(band),
                         "values":{"ssid":ssid,"key":encrypt_key(key),"encryption":mode}}
                try:
                    self._ubus("uci","set",payload,write=True)
                    self._apply()
                    time.sleep(0.5)
                    back=self._ubus("uci","get",{"config":"wireless","type":"wifi-iface","section":"default_radio"+str(band)})
                    profile=back.get("values") if isinstance(back,dict) else None
                    if not isinstance(profile,dict) or profile.get("device")!="radio"+str(band) or profile.get("ifname")!="wl"+str(band) or profile.get("ssid")!=ssid or profile.get("encryption")!=mode or not compare_digest(decrypt_key(profile.get("key")),key):
                        raise MutationUncertain("Wi-Fi profile readback unverified")
                    return True
                except (KaonError,WifiError):raise MutationUncertain("Wi-Fi save uncertain; do not retry") from None
            finally:self.close()


    def system_action(self,action,confirmed):
        if confirmed is not True or action not in MAINTENANCE:raise FormUnavailable("Unverified maintenance action or missing confirmation")
        with self._lock:
            self._login()
            try:
                self._identity(True)
                self._pause_until=time.monotonic()+180
                if action=="system_reset":self._reset_pending=True
                try:
                    reply=self._ubus(*MAINTENANCE[action],{},write=True)
                    return "accepted" if isinstance(reply,dict) and reply.get("status")=="ok" else "uncertain"
                except KaonError:
                    # Reboot/factory reset may disconnect immediately. Never
                    # repeat the operation to obtain a response.
                    return "uncertain"
            finally:self.close()
