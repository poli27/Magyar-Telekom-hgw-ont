"""Private LAN-only, pinned KAON CG3000 API. Explicit schema owned operations only."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from hashlib import md5, sha256
from hmac import compare_digest
from http.client import HTTPSConnection, HTTPException
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from .clients import parse_clients
from .parser import (parse_cm,parse_system,parse_wan,parse_lan,parse_internet,parse_startup,
                     parse_channels,summarize_channels,parse_wifi,parse_wps,parse_interfaces,parse_security_log)
from .wifi import KaonWifiForm,WifiError,valid_payload
from .nat import NatError,lan_subnet,parse_kaon_rules,parse_kaon_dmz,valid_rule,valid_dmz,overlap,kaon_add_payload,valid_kaon_payload

AUTH_PATH="/api/auth/token"
_NETWORKS=tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
_MAX_BODY=2_500_000
CM="/api/device/info/cm"
SYSTEM="/api/device/info/system"
WAN="/api/device/info/wan"
LAN="/api/device/info/lan"
NET="/api/device/info/netstatistic"
INTERNET="/api/device/internet"
STARTUP="/api/cm/startup-procedure"
DOWN="/api/cm/down-channel-status"
UP="/api/cm/up-channel-status"
WIRELESS="/api/wireless"
WPS="/api/wireless/wps"
LOG="/api/management/security-log/log"
MTA_STARTUP="/api/mta/status/startup-procedure"
MTA_LINE="/api/mta/status/line"
NAT="/api/access-control/nat/port-forwarding"
DMZ="/api/access-control/dmz-host"
LAN4="/api/network/lan-ipv4"
CLIENT_DHCP4="/api/device/info/dhcpv4"
CLIENT_ARP="/api/device/info/arptable"
RESET="/api/operation/factory-reset"
REBOOT="/api/operation/reboot"
_READ_PATHS=frozenset((CLIENT_DHCP4,CLIENT_ARP,AUTH_PATH,CM,SYSTEM,WAN,LAN,NET,INTERNET,STARTUP,DOWN,UP,WIRELESS,WPS,LOG,MTA_STARTUP,MTA_LINE,NAT,DMZ,LAN4))
_WRITE_PATHS=frozenset((WIRELESS,))

class KaonError(Exception):
    """Fixed sanitized API error; no response body or secrets."""

class AuthenticationError(KaonError):
    """Invalid admin credentials or an unverified login response."""

class CertificateError(KaonError):
    """Certificate is not approved or changed."""

class TokenExpired(KaonError):
    """Authenticated token was rejected."""

class FormUnavailable(KaonError):
    """The actual writable schema or requested option isn't confirmed."""

class MutationUncertain(KaonError):
    """A submitted change may or may not have succeeded; no automatic retry."""

def private_ipv4(host):
    try:
        addr=ipaddress.IPv4Address(host)
        return any(addr in n for n in _NETWORKS)
    except (ValueError,TypeError):
        return False

def _context():
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname=False
    context.verify_mode=ssl.CERT_NONE  # an exact SHA256 pin is enforced before application data
    return context

def discover_fingerprint(host):
    """No credentials or HTTP requests during initial certificate inspection."""
    if not private_ipv4(host):
        raise KaonError("Local private IPv4 address required")
    try:
        with socket.create_connection((host,443),timeout=10) as sock:
            with _context().wrap_socket(sock,server_hostname=host) as tls:
                return sha256(tls.getpeercert(binary_form=True)).hexdigest()
    except (OSError,ValueError,ssl.SSLError):
        raise KaonError("Unable to read the modem certificate") from None

class _PinnedHTTPSConnection(HTTPSConnection):
    def __init__(self,host,fingerprint):
        super().__init__(host,443,timeout=12,context=_context())
        self.fingerprint=fingerprint
    def connect(self):
        super().connect()
        actual=sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
        if not compare_digest(actual,self.fingerprint):
            self.close()
            raise CertificateError("Modem certificate changed")

def _auth_payload(user,password,challenge):
    if not isinstance(challenge,str) or not re.fullmatch(r"[\x21-\x7e]{1,512}",challenge):
        raise AuthenticationError("Malformed KAON challenge")
    return {"auth":{"username":base64.b64encode(user.encode("utf-8")).decode("ascii"),
                    "authHash":md5((user+"_"+password+"_"+challenge).encode("utf-8"),usedforsecurity=False).hexdigest()}}

class KaonClient:
    def __init__(self,host,username,password,fingerprint,expected_id=None,expected_mac=None):
        if not private_ipv4(host):
            raise KaonError("Local private IPv4 address required")
        if not isinstance(fingerprint,str) or not re.fullmatch("[0-9a-fA-F]{64}",fingerprint):
            raise CertificateError("Invalid certificate fingerprint")
        if not username or not password:
            raise AuthenticationError("Admin credentials required")
        self.host=host
        self.username=username
        self.password=password
        self.fingerprint=fingerprint.lower()
        self.expected_id=expected_id
        self.expected_mac=expected_mac
        self._token=None
        self._lock=threading.Lock()
        self._factory_reset_pending=False
        self._reboot_until=0.0

    def _connection(self):
        return _PinnedHTTPSConnection(self.host,self.fingerprint)

    def _request(self,method,path,body=None,*,auth=True):
        if method=="GET":
            if path not in _READ_PATHS or body is not None:
                raise KaonError("Read request not allowed")
        elif method=="POST" and path==AUTH_PATH:
            if auth or not isinstance(body,dict) or set(body)!={"auth"} or not isinstance(body["auth"],dict) or set(body["auth"])!={"username","authHash"}:
                raise KaonError("Login request not allowed")
        elif method=="POST" and path in (RESET,REBOOT):
            if not auth or body is not None:
                raise KaonError("Maintenance request not allowed")
        elif method=="PUT" and path in _WRITE_PATHS:
            if not auth or not valid_payload(body,self._token):raise KaonError("Write request not allowed")
        elif method in ("PUT","DELETE") and path in (NAT,DMZ):
            if not auth or not valid_kaon_payload(method,path,body):raise KaonError("Unverified NAT/DMZ request")
        else:
            raise KaonError("Unsupported request")
        if auth and not self._token:
            raise AuthenticationError("No authenticated session")
        conn=self._connection()
        headers={"Accept":"application/json","Accept-Encoding":"identity","Connection":"close",
                 "Referer":f"https://{self.host}/","Origin":f"https://{self.host}"}
        if auth:
            headers["X-Auth-Token"]=self._token
        data=None
        if body is not None:
            data=json.dumps(body,ensure_ascii=False,separators=(",",":")).encode("utf-8")
            headers["Content-Type"]="application/json"
        try:
            conn.request(method,path,data,headers)
            response=conn.getresponse()
            if response.status==445:
                self._token=None
                raise AuthenticationError("Modem rejected further login attempts")
            if response.status in (401,403):
                if auth:
                    self._token=None
                    raise TokenExpired("Modem rejected current token")
                raise AuthenticationError("Modem authentication rejected")
            if response.status not in (200,201,204):
                raise KaonError("Unexpected modem response")
            payload=response.read(_MAX_BODY+1)
            if len(payload)>_MAX_BODY:
                raise KaonError("Oversized modem response")
            if not payload:
                return None
            try:
                result=json.loads(payload)
            except (json.JSONDecodeError,UnicodeDecodeError):
                if method=="PUT" and path==WIRELESS or method in ("PUT","DELETE") and path in (NAT,DMZ):
                    # Live native SAVE HTTP200 may be empty or non-JSON.
                    # Never infer success from the text; readback is mandatory.
                    return None
                if path==AUTH_PATH:
                    raise AuthenticationError("Not a verified KAON login response") from None
                raise KaonError("Unexpected modem response format") from None
            if method=="POST" and path in (RESET,REBOOT) and result is None:
                # The actual lab modem answered HTTP200 with JSON null for reboot.
                return None
            if method in ("PUT","DELETE") and path in (NAT,DMZ) and result is None:return None
            if not isinstance(result,dict):
                raise KaonError("Unexpected modem response format")
            return result
        except KaonError:
            raise
        except (OSError,ssl.SSLError,HTTPException,ValueError):
            raise KaonError("Modem connection failed") from None
        finally:
            conn.close()

    def login(self):
        if self._factory_reset_pending or time.monotonic()<self._reboot_until:
            raise KaonError("Modem maintenance pending; polling suspended")
        if self._token is not None:
            return
        response=self._request("GET",AUTH_PATH,auth=False)
        auth=response.get("auth") if isinstance(response,dict) else None
        if not isinstance(auth,dict):
            raise AuthenticationError("Not a verified KAON login challenge")
        body=_auth_payload(self.username,self.password,auth.get("challenge"))
        reply=self._request("POST",AUTH_PATH,body,auth=False)
        token=reply.get("token") if isinstance(reply,dict) else None
        value=token.get("id") if isinstance(token,dict) else None
        if not isinstance(value,(str,int)) or isinstance(value,bool) or not re.fullmatch(r"[\x21-\x7e]{1,512}",str(value)):
            raise AuthenticationError("Modem did not authorize a session")
        self._token=str(value)

    def close(self):
        # The verified GUI discards local token on logout; do not invent a
        # server-side logout command or persist token in HA.
        self._token=None

    def poll(self):
        with self._lock:
            self.login()
            try:
                return self._poll_authenticated()
            except TokenExpired:
                # A normal read-only session can refresh the expired token ONCE.
                self.close()
                self.login()
                try:
                    return self._poll_authenticated()
                except TokenExpired:
                    raise AuthenticationError("Fresh modem session rejected") from None

    def _poll_authenticated(self):
        try:
            cm_raw=self._request("GET",CM)
            data=self._check_model(cm_raw)
        except ValueError:
            raise KaonError("Not a verified KAON CG3000") from None
        for path,parser in ((SYSTEM,parse_system),(WAN,parse_wan),(LAN,parse_lan),(INTERNET,parse_internet),
                            (STARTUP,parse_startup),(WIRELESS,self._map_wifi),(WPS,parse_wps),(LOG,parse_security_log)):
            try:
                data.update(parser(self._request("GET",path)))
            except (TokenExpired,AuthenticationError):
                raise
            except (KaonError,ValueError):
                continue
        def optional_table(path,parser,default):
            try:return parser(self._request("GET",path))
            except (TokenExpired,AuthenticationError):raise
            except (KaonError,ValueError):return default
        ds=optional_table(DOWN,parse_channels,None)
        us=optional_table(UP,lambda raw:parse_channels(raw,True),None)
        if ds is not None or us is not None:
            measured=summarize_channels(ds or [],us or [])
            if ds is None:
                for key in ("downstream_channels","ds30_channels","ds31_channels","ds_power_min","ds_power_max","snr_min","snr_max","ds30_table","ds31_table"):
                    measured.pop(key,None)
            if us is None:
                for key in ("upstream_channels","us_power_min","us_power_max","us_table"):
                    measured.pop(key,None)
            data.update(measured)
        interfaces=optional_table(NET,parse_interfaces,None)
        if interfaces is not None:data["interfaces"]=interfaces
        try:
            ident=self._routed_identity(cm_raw)
            wan=self._request("GET",WAN)
            if self._nat_enabled(wan):
                data["routed_identity"]=ident
                lan=lan_subnet(self._request("GET",LAN4))
                if lan is not None:
                    data["lan_ipv4"],data["lan_mask"]=lan
                    rules=parse_kaon_rules(self._request("GET",NAT))
                    if rules is not None:
                        data["port_forward_rules"]=rules
                        data["port_forward_count"]=len(rules)
                        data["port_forward_available"]=True
                        data["port_forward_writable"]=True
                    dmz=parse_kaon_dmz(self._request("GET",DMZ))
                    if dmz is not None:
                        data["dmz_enabled"]=dmz["enabled"]
                        data["dmz_destination"]=dmz["destination"] or "—"
                        data["dmz_status"]="Bekapcsolva" if dmz["enabled"] else "Kikapcsolva"
                        data["dmz_writable"]=True
        except (TokenExpired,AuthenticationError):raise
        except (KaonError,ValueError):pass
        try:
            clients=parse_clients(self._request("GET",CLIENT_DHCP4),self._request("GET",CLIENT_ARP))
        except (TokenExpired,AuthenticationError):raise
        except (KaonError,ValueError):
            data["client_list_status"]="unavailable"
        else:
            data["client_list_status"]="available"
            data["connected_clients"]=clients
            # This firmware reports only leases/ARP, not online association.
            # Do not publish a misleading active-client count sensor.
        data["last_success"]=datetime.now(timezone.utc)
        return data

    def _map_wifi(self,raw):
        data=parse_wifi(raw)
        try:
            form=KaonWifiForm.parse(raw,self._token)
        except WifiError:
            return data
        for band,prefix in ((0,"wifi_24"),(1,"wifi_5")):
            data[prefix+"_radio_writable"]=form.radio(band)
            data[prefix+"_radio_enabled"]=form.wlan(band)["status"]
            independent=band==0 or not form.steering()
            data[prefix+"_profile_writable"]=form.profile(band) and independent
            data[prefix+"_security_options"]=form.security_options(band) if independent else []
        data["wifi_24_steering_writable"]=True
        data["wifi_24_steering_enabled"]=form.steering()
        return data

    def _check_model(self, raw):
        data=parse_cm(raw)
        if self.expected_id is not None:
            mac=str(data.get("cm_mac") or "").replace(":","").replace("-","").lower()
            if data.get("hardware_version")!="CG3000 REV: V1.2" or str(data.get("serial") or "").lower()!=self.expected_id or mac!=self.expected_mac:
                raise FormUnavailable("Configured CG3000 identity mismatch")
        return data

    def _verify_identity(self):
        try:
            self._check_model(self._request("GET",CM))
        except TokenExpired:
            # One fresh auth only BEFORE attempting any mutation.
            self.close()
            self.login()
            try:
                self._check_model(self._request("GET",CM))
            except TokenExpired:
                raise AuthenticationError("Fresh modem session rejected") from None
            except ValueError:
                raise FormUnavailable("Not a verified KAON CG3000") from None
        except ValueError:
            raise FormUnavailable("Not a verified KAON CG3000") from None

    def change_wifi(self,band,field,wanted):
        if type(band) is not int or band not in (0,1) or field not in ("radio","ssid","password","security","steering"):
            raise FormUnavailable("Unsupported Wi-Fi setting")
        with self._lock:
            self.login()
            self._verify_identity()
            try:
                fresh=KaonWifiForm.parse(self._request("GET",WIRELESS),self._token)
                if not fresh.change(band,field,wanted):
                    return "unchanged"
                payload=fresh.payload()
            except (WifiError,ValueError):
                raise FormUnavailable("Verified writable modem form unavailable") from None
            try:
                self._request("PUT",WIRELESS,payload)
                # Native GUI allows 25 seconds. A real device applied the
                # change after 4–5 seconds. Only repeat read-only verification
                # while the original token remains valid; never repeat PUT.
                deadline=time.monotonic()+25
                for attempt in range(5):
                    remaining=deadline-time.monotonic()
                    if remaining<=0:break
                    time.sleep(min(5,remaining))
                    try:
                        check=KaonWifiForm.parse(self._request("GET",WIRELESS),self._token)
                        if check.matches(band,field,wanted) and fresh.equivalent_settings(check):
                            return "verified"
                    except (AuthenticationError,TokenExpired,CertificateError):
                        break
                    except (KaonError,WifiError,ValueError):
                        continue
                raise MutationUncertain("Modem did not verify change")
            except (KaonError,WifiError,ValueError):
                raise MutationUncertain("Save may have been applied; check fresh modem status, do not retry automatically") from None

    @staticmethod
    def _routed_identity(raw):
        b=raw.get("out-body") if isinstance(raw,dict) else None
        if not isinstance(b,dict) or b.get("hardware-version")!="CG3000 REV: V1.2":raise FormUnavailable("Verified CG3000 revision required")
        serial=b.get("cm-sn");mac=b.get("cm-hwaddr")
        if not isinstance(serial,str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,80}",serial) or not isinstance(mac,str):raise FormUnavailable("Verified modem identity unavailable")
        mac=mac.replace(":","").replace("-","").lower()
        if not re.fullmatch(r"[a-f0-9]{12}",mac) or mac in ("0"*12,"f"*12):raise FormUnavailable("Verified CM MAC required")
        return {"serial":serial.lower(),"cm_mac":mac}

    @staticmethod
    def _nat_enabled(raw):
        b=raw.get("out-body") if isinstance(raw,dict) else None
        return isinstance(b,dict) and b.get("use-nat")=="Enabled"

    def _fresh_routed(self,expected):
        actual=self._routed_identity(self._request("GET",CM))
        if not isinstance(expected,dict) or set(expected)!={"serial","cm_mac"} or actual!=expected:raise FormUnavailable("Modem identity changed")
        if not self._nat_enabled(self._request("GET",WAN)):raise FormUnavailable("Verified routed mode required")

    def _nat_readback(self):
        rows=parse_kaon_rules(self._request("GET",NAT))
        if rows is None:raise MutationUncertain("No verified NAT table")
        return rows

    def change_port_forward(self,action,rule,expected):
        if action not in ("add","delete") or not isinstance(rule,dict):raise FormUnavailable("Invalid forwarding operation")
        with self._lock:
            self.login();self._fresh_routed(expected)
            lan=lan_subnet(self._request("GET",LAN4))
            before=parse_kaon_rules(self._request("GET",NAT))
            if lan is None or before is None:raise FormUnavailable("Verified LAN and NAT table required")
            old={r["id"]:r for r in before}
            if action=="add":
                try:
                    wanted=valid_rule(rule,*lan)
                    if overlap(before,wanted) or any(row["description"]==wanted["description"] for row in before):raise NatError("Conflicting forwarding rule")
                except NatError:raise FormUnavailable("Invalid or conflicting forwarding rule") from None
                payload=kaon_add_payload(wanted)
                try:
                    self._request("PUT",NAT,payload)
                    after={r["id"]:r for r in self._nat_readback()}
                    extra=set(after)-set(old)
                    if len(extra)!=1 or any(after.get(k)!=v for k,v in old.items()):raise MutationUncertain("NAT table mismatch")
                    row=after[next(iter(extra))]
                    if row.get("enabled") is not True or row.get("origin")!="Static" or row.get("external_end")!=wanted["external_port"] or row.get("internal_end")!=wanted["internal_port"] or any(row.get(k)!=v for k,v in wanted.items()):raise MutationUncertain("Created rule mismatch")
                    return True
                except KaonError:raise MutationUncertain("Forwarding save uncertain; do not retry automatically") from None
            requested=old.get(rule.get("id"))
            if requested is None or requested!=rule or requested.get("origin")!="Static" or requested.get("remote_host")!="":raise FormUnavailable("Mapping changed or not deletable")
            try:
                self._request("DELETE",NAT,{"in-body":{"name":requested["id"]}})
                after={r["id"]:r for r in self._nat_readback()}
                if after!={k:v for k,v in old.items() if k!=requested["id"]}:raise MutationUncertain("Deletion readback differs")
                return True
            except KaonError:raise MutationUncertain("Forwarding deletion uncertain; do not retry automatically") from None

    def change_dmz(self,data,confirmed,expected):
        if confirmed is not True:raise FormUnavailable("Explicit DMZ confirmation required")
        with self._lock:
            self.login();self._fresh_routed(expected)
            lan=lan_subnet(self._request("GET",LAN4));before=parse_kaon_dmz(self._request("GET",DMZ))
            if lan is None or before is None:raise FormUnavailable("Verified LAN and DMZ required")
            try:wanted=valid_dmz(data,*lan)
            except NatError:raise FormUnavailable("Invalid DMZ destination") from None
            if not wanted["enabled"]:wanted["destination"]=""
            if wanted==before:return True
            try:
                self._request("PUT",DMZ,{"in-body":{"dmz-host":True,"ip-address":wanted["destination"]}})
                if parse_kaon_dmz(self._request("GET",DMZ))!=wanted:raise MutationUncertain("DMZ readback mismatch")
                return True
            except KaonError:raise MutationUncertain("DMZ outcome uncertain; inspect modem, do not retry") from None

    def system_action(self,action,confirmed=False):
        if confirmed is not True or action not in ("system_reset","system_reboot"):
            raise FormUnavailable("Explicit confirmation required")
        with self._lock:
            self.login()
            self._verify_identity()
            if action=="system_reset":
                self._factory_reset_pending=True
                path=RESET
            else:
                self._reboot_until=time.monotonic()+180
                path=REBOOT
            try:
                # The verified native GUI POSTs an empty body.
                response=self._request("POST",path)
                if response is None:
                    return "accepted"
                if isinstance(response,dict) and not response.get("error") and not response.get("errors") and response.get("success") is not False and str(response.get("status","")).lower() not in ("error","failed","failure","denied"):
                    return "accepted"
            except KaonError:
                pass
            finally:
                # A submitted command may restart/reset the modem. No logout
                # or further request is issued, and no retry is attempted.
                self.close()
            return "uncertain"
