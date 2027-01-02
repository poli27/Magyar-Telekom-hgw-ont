"""TLS-pinned FGA2233 SRP polling and explicitly requested verified operations."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from http.cookies import SimpleCookie, CookieError
import ipaddress
import json
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import urlencode
from .parser import (parse_system, parse_gpon, parse_internet, parse_lan, parse_wifi, parse_diagnostics, parse_interfaces, parse_clients, _parse)
from . import native_diagnostics as diag
from .wifi_form import WIFI, GUEST, WifiForm, FormError, valid_payload, CSRF_RE, visible_key

N = int("""AC6BDB41 324A9A9B F166DE5E 1389582F AF72B665 1987EE07 FC319294
3DB56050 A37329CB B4A099ED 8193E075 7767A13D D52312AB 4B03310D
CD7F48A9 DA04FD50 E8083969 EDB767B0 CF609517 9A163AB3 661A05FB
D5FAAAE8 2918A996 2F0B93B8 55F97993 EC975EEA A80D740A DBF4FF74
7359D041 D5C33EA7 1D281E44 6B14773B CA97B43A 23FB8016 76BD207A
436C6481 F1D2B907 8717461A 5B9D32E6 88F87748 544523B5 24B0D57D
5EA77A27 75D2ECFA 032CFBDB F52FB378 61602790 04E57AE6 AF874E73
03CE5329 9CCC041C 7BC308D8 2A5698F3 A8D0C382 71AE35F8 E9DBFBB6
94B5C803 D89F7AE4 35DE236D 525F5475 9B65E372 FCD68EF2 0FA7111F
9E4AFF73""".replace(" ", "").replace("\n", ""), 16)
G = 2
K_MULTIPLIER = int("05b9e8ef059c6b32ea59fc1d322d37f04aa30bae5aa9003b8321e21ddb04e300",16)
PROOF_PREFIX = bytes.fromhex("4a76a9a2402bdd18123389b72ebbda50a30f65aedb90d7273130edea4b29cc4c")
_NETWORKS = tuple(ipaddress.ip_network(s) for s in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
_MAX_BODY = 2_500_000
SYSTEM = "/modals/system-info-modal.lp"
RESET = "/modals/system-config-modal.lp"
CLIENTS = "/modals/ipv6devices-modal.lp"
_GUEST = GUEST
GUEST_VERIFIED={0:{"radio","ssid","password","security"},1:{"radio","ssid","password","security"}}
GUEST_SECURITY=("wpa2-psk","wpa2-wpa3-psk")
_READ_PATHS = frozenset(("/",SYSTEM,RESET,CLIENTS,"/modals/gpon-info-modal.lp","/modals/internet-modal.lp",
    diag.PATH,"/modals/ethernet-modal.lp","/modals/diagnostics-connection-modal.lp","/modals/diagnostics-network-modal.lp",*WIFI,*_GUEST))


class OntError(Exception):
    """Sanitized exception; never includes payloads or credentials."""

class MutationUncertain(OntError):
    """A submitted change could not be verified; never retry automatically."""

class FormUnavailable(OntError):
    """Verified writable form or required control not available."""

class AuthenticationError(OntError):
    """Authentication was rejected."""

class CertificateError(OntError):
    """Certificate changed or not approved."""

def H(data: bytes) -> bytes:
    return sha256(data).digest()

def as_int(b: bytes) -> int:
    return int.from_bytes(b, "big")

def minimal(n: int) -> bytes:
    return n.to_bytes(max(1, (n.bit_length()+7)//8), "big")

def strict_hex(value, max_length=512) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9]+", value) or len(value) % 2 or len(value) > max_length:
        raise AuthenticationError("Malformed authentication response")
    return bytes.fromhex(value)

def proof(user: str, password: str, a: int, salt_hex: str, b_hex: str) -> tuple[str,str,bytearray]:
    """Return client and expected server proof for the modem's SHA-256 SRP implementation."""
    salt = strict_hex(salt_hex)
    b_bytes = strict_hex(b_hex)
    B = as_int(b_bytes)
    if not 0 < B < N or not 0 < a < N:
        raise AuthenticationError("Invalid public key")
    A = pow(G, a, N)
    u = as_int(H(A.to_bytes(256,"big") + B.to_bytes(256,"big")))
    if not u:
        raise AuthenticationError("Invalid challenge")
    user_b = user.encode("utf-8")
    x = as_int(H(salt + H((user + ":" + password).encode("utf-8"))))
    base = (B - K_MULTIPLIER * pow(G,x,N)) % N
    if not base:
        raise AuthenticationError("Invalid shared secret")
    S = pow(base, (a + u*x) % N, N)
    if not S:
        raise AuthenticationError("Invalid shared secret")
    key = H(minimal(S))
    a_bytes = minimal(A)
    M = H(PROOF_PREFIX + H(user_b) + salt + a_bytes + b_bytes + key)
    return M.hex(), H(a_bytes + M + key).hex(), bytearray(key)

def private_ipv4(host: str) -> bool:
    try:
        addr = ipaddress.IPv4Address(host)
        return any(addr in network for network in _NETWORKS)
    except (ValueError,TypeError):
        return False

def _context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # explicit certificate pin verified before request
    return context

def discover_fingerprint(host: str) -> str:
    """No credentials or HTTP requests during initial certificate inspection."""
    if not private_ipv4(host):
        raise OntError("Use a private LAN address")
    try:
        with socket.create_connection((host,443), timeout=12) as sock:
            with _context().wrap_socket(sock, server_hostname=host) as tls:
                return sha256(tls.getpeercert(binary_form=True)).hexdigest()
    except (OSError, ssl.SSLError, ValueError):
        raise OntError("Unable to read ONT certificate") from None

class _PinnedHTTPSConnection(HTTPSConnection):
    def __init__(self, host, fingerprint):
        super().__init__(host, port=443, timeout=12, context=_context())
        self.fingerprint = fingerprint

    def connect(self):
        super().connect()
        actual = sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
        if not compare_digest(actual, self.fingerprint):
            self.close()
            raise CertificateError("ONT certificate changed")

class _TokenParser(HTMLParser):
    token = ""
    def handle_starttag(self, tag, attrs):
        if tag.lower() != "meta":
            return
        attrs = dict(attrs)
        if str(attrs.get("name","")).lower() == "csrftoken":
            value = attrs.get("content")
            if isinstance(value,str) and re.fullmatch(r"[a-fA-F0-9]{16,128}",value):
                self.token = value

def csrf_from_html(html):
    parser = _TokenParser()
    parser.feed(html)
    if not parser.token:
        raise AuthenticationError("Login page has no CSRF token")
    return parser.token

class FGA2233Client:
    def __init__(self, host, username, password, fingerprint, expected_serial=None, expected_mac=None):
        if not private_ipv4(host):
            raise OntError("Use a private LAN address")
        if not isinstance(fingerprint,str) or not re.fullmatch(r"[a-fA-F0-9]{64}", fingerprint):
            raise CertificateError("Missing or invalid certificate fingerprint")
        self.host = host
        self.username = username
        self.password = password
        self.fingerprint = fingerprint.lower()
        self.expected_serial = expected_serial
        self.expected_mac = expected_mac
        self._cookies = {}
        self._csrf = ""
        self._logged_in = False
        self._lock = threading.Lock()
        self._session_key = None
        self._factory_reset_pending = False
        self._reboot_until = 0.0

    def _request(self, method, path, form=None, *, status_codes=(200,), diagnostic_deadline=None):
        if method not in ("GET","POST") or not path.startswith("/") or path.startswith("//") or "\r" in path or "\n" in path:
            raise OntError("Unsupported request")
        if method == "GET":
            if path not in _READ_PATHS or form is not None:
                raise OntError("Read request not allowed")
        else:
            if not isinstance(form,dict) or not isinstance(form.get("CSRFtoken"),str) or not CSRF_RE.fullmatch(form["CSRFtoken"]) or form.get("CSRFtoken")!=self._csrf:
                raise OntError("Write request not allowed")
            keys=set(form)
            permitted=(
                path=="/authenticate" and keys in ({"CSRFtoken","I","A"},{"CSRFtoken","M"})
                or self._logged_in and path=="/" and keys=={"CSRFtoken","do_signout"} and form.get("do_signout")=="1"
                or self._logged_in and path in (*WIFI,*GUEST) and valid_payload(form,path)
                or self._logged_in and path==diag.PATH and diagnostic_deadline is not None and diag.valid_payload(form)
                or self._logged_in and path==RESET and keys=={"action","CSRFtoken"} and form.get("action") in ("system_reset","system_reboot")
            )
            if not permitted:
                raise OntError("Write request not allowed")
        if path==diag.PATH and (not self._logged_in or diagnostic_deadline is None or diagnostic_deadline<=time.monotonic()):
            raise OntError("Diagnostic session or deadline unavailable")
        conn = _PinnedHTTPSConnection(self.host, self.fingerprint)
        if path==diag.PATH:
            conn.timeout=min(12,diagnostic_deadline-time.monotonic())
        headers = {"Accept":"*/*", "Accept-Encoding":"identity", "X-Requested-With":"XMLHttpRequest",
                   "Origin":f"https://{self.host}", "Referer":f"https://{self.host}/",
                   "User-Agent":"Home Assistant ONT integration"}
        if self._cookies:
            headers["Cookie"] = "; ".join(k+"="+v for k,v in self._cookies.items())
        data = None
        if form is not None:
            data = urlencode(form).encode("ascii")
            headers["Content-Type"]="application/x-www-form-urlencoded; charset=UTF-8"
        try:
            conn.request(method, path, data, headers)
            response = conn.getresponse()
            for name,val in response.getheaders():
                if name.lower()=="set-cookie":
                    cookie = SimpleCookie()
                    try:
                        cookie.load(val)
                    except CookieError:
                        continue
                    for k,v in cookie.items():
                        if k and re.fullmatch(r"[A-Za-z0-9_-]{1,100}",k):
                            if v["max-age"] == "0" or not v.value:
                                self._cookies.pop(k,None)
                            elif "\r" not in v.coded_value and "\n" not in v.coded_value:
                                self._cookies[k]=v.coded_value
            if response.status not in status_codes:
                if response.status in (401,403):
                    raise AuthenticationError("ONT rejected authentication")
                raise OntError("ONT returned an unexpected HTTP status")
            if path==diag.PATH:
                payload=bytearray()
                while True:
                    remaining=diagnostic_deadline-time.monotonic()
                    if remaining<=0:raise OntError("Diagnostic deadline expired")
                    if conn.sock is not None:conn.sock.settimeout(min(12,remaining))
                    chunk=response.read1(min(4096,diag.MAX_BODY+1-len(payload)))
                    if not chunk:break
                    payload.extend(chunk)
                    if len(payload)>diag.MAX_BODY:raise OntError("Diagnostic response too large")
            else:payload = response.read(_MAX_BODY+1)
            if len(payload)>_MAX_BODY:
                raise OntError("ONT returned an oversized response")
            return payload.decode("utf-8","replace")
        except OntError:
            raise
        except (OSError, ssl.SSLError, HTTPException, ValueError):
            raise OntError("ONT connection failed") from None
        finally:
            conn.close()

    def _auth_json(self, form):
        try:
            response = json.loads(self._request("POST","/authenticate",form))
        except (json.JSONDecodeError,UnicodeDecodeError):
            raise AuthenticationError("Invalid authentication response") from None
        if not isinstance(response,dict):
            raise AuthenticationError("Invalid authentication response")
        return response

    def login(self):
        if self._factory_reset_pending or time.monotonic()<self._reboot_until:
            raise OntError("ONT maintenance pending; polling suspended")
        self._clear_session()
        self._csrf = csrf_from_html(self._request("GET","/"))
        a = secrets.randbits(256) or 1
        A = minimal(pow(G,a,N)).hex()
        first = self._auth_json({"CSRFtoken":self._csrf, "I":self.username, "A":A})
        client, server, key = proof(self.username,self.password,a,first.get("s"),first.get("B"))
        try:
            reply = self._auth_json({"CSRFtoken":self._csrf, "M":client})
            if not isinstance(reply.get("M"),str) or not compare_digest(reply["M"].lower(), server):
                raise AuthenticationError("Server proof did not match")
            self._logged_in = True
            self._session_key=bytearray(key)
            self._csrf = csrf_from_html(self._request("GET","/"))
        finally:
            key[:] = b"\0"*len(key)

    def _clear_session(self):
        self._logged_in=False
        self._cookies.clear()
        self._csrf=""
        if self._session_key is not None:
            self._session_key[:]=b"\0"*len(self._session_key)
            self._session_key=None

    def logout(self):
        try:
            if self._logged_in and self._csrf:
                self._request("POST","/",{"do_signout":"1","CSRFtoken":self._csrf},status_codes=(200,302,303))
        except OntError:
            pass
        finally:
            self._clear_session()

    def poll(self):
        with self._lock:
            try:
                self.login()
                return self._poll_authenticated()
            finally:
                self.logout()

    def _check_system(self):
        data=parse_system(self._request("GET",SYSTEM))
        if self.expected_serial is not None:
            mac=(data.get("mac") or "").replace(":","").replace("-","").upper()
            if data.get("manufacturer_name")!="FGA2233" or data.get("serial")!=self.expected_serial or mac!=self.expected_mac:
                raise OntError("Configured modem identity mismatch")
        return data

    def _poll_authenticated(self):
        try:
            data = self._check_system()
            data.update(parse_gpon(self._request("GET","/modals/gpon-info-modal.lp")))
        except ValueError:
            raise OntError("Unexpected FGA2233 firmware data") from None
        pages = (
            ("/modals/internet-modal.lp",parse_internet),
            ("/modals/ethernet-modal.lp",parse_lan),
            (WIFI[0],lambda html:self._map_wifi(html,"wifi_24",0)),
            (WIFI[1],lambda html:self._map_wifi(html,"wifi_5",1)),
            ("/modals/wireless-modal.lp?radio=radio_2G&iface=wl0_1",lambda html:self._map_guest(html,"guest_24",0)),
            ("/modals/wireless-modal.lp?radio=radio_5G&iface=wl1_1",lambda html:self._map_guest(html,"guest_5",1)),
            ("/modals/diagnostics-connection-modal.lp",parse_diagnostics),
            ("/modals/diagnostics-network-modal.lp",parse_interfaces),
        )
        for path, parser in pages:
            try:
                data.update(parser(self._request("GET",path)))
            except AuthenticationError:
                raise
            except (OntError, ValueError):
                # Optional firmware pages may be absent. Never manufacture values.
                continue
        # On the verified firmware, independent 5GHz radio while steering
        # active turns steering off and 5GHz security can change WPS.
        data["wifi_5_security_options"]=[]
        data["wifi_24_security_options"]=[m for m in data.get("wifi_24_security_options",[]) if m in ("wpa2-psk","wpa2-wpa3-psk")]
        if data.get("wifi_24_steering_enabled") is not False:
            data["wifi_5_profile_writable"]=False
            data["wifi_5_radio_writable"]=False
        for b,main,guest in ((0,"wifi_24","guest_24"),(1,"wifi_5","guest_5")):
            if data.get(main+"_radio_enabled") is not True:
                data[guest+"_radio_writable"]=False
                data[guest+"_profile_writable"]=False
                data[guest+"_ssid_writable"]=False
                data[guest+"_password_writable"]=False
                data[guest+"_security_options"]=[]
        # Same authenticated poll, only the explicitly verified native GET.
        # Keep client details in coordinator memory; never entity attributes,
        # diagnostics, logs, storage or a separate network scan.
        try:
            clients=parse_clients(self._request("GET",CLIENTS))
        except AuthenticationError:raise
        except (OntError,ValueError):
            data["client_list_status"]="unavailable"
        else:
            data["client_list_status"]="available"
            data["connected_clients"]=clients
            # Green was verified live; unknown states are not guessed.
            data["connected_clients_count"]=sum(row["online"] is True for row in clients)
        data["last_success"]=datetime.now(timezone.utc)
        return data

    @staticmethod
    def _map_wifi(html,prefix,band):
        data=parse_wifi(html,prefix)
        try:
            form=WifiForm.parse(html,WIFI[band])
        except FormError:
            try:
                read_only=WifiForm.parse(html,WIFI[band],snapshot=True)
                if read_only.values.get("admin_state") in ("0","1"):data[prefix+"_radio_enabled"]=read_only.values["admin_state"]=="1"
            except FormError:pass
            return data
        # Capability flags only. Never copy serialized form or passwords.
        data[prefix+"_radio_writable"]=form.radio()
        data[prefix+"_radio_enabled"]=form.values.get("admin_state")=="1"
        data[prefix+"_profile_writable"]=form.profile()
        data[prefix+"_security_options"]=form.security_options()
        data[prefix+"_security_value"]=form.values.get("security")
        if band==0 and form.steering():
            data[prefix+"_steering_writable"]=True
            data[prefix+"_steering_enabled"]=form.values.get("band_steer_enabled")=="1"
        return data

    @staticmethod
    def _map_guest(html,prefix,band):
        data=parse_wifi(html,prefix)
        try:
            form=WifiForm.parse(html,GUEST[band])
        except FormError:
            return data
        secure=(form.profile() and form.values.get("ap_isolation")=="1" and form.values.get("security") in GUEST_SECURITY and visible_key(form.values.get("wpa3")) is not None)
        data[prefix+"_radio_enabled"]=form.values.get("ap_enabled")=="1"
        data[prefix+"_radio_writable"]=secure and form.values.get("security")=="wpa2-psk" and "radio" in GUEST_VERIFIED[band]
        data[prefix+"_profile_writable"]=secure and form.values.get("ap_enabled")=="0" and "ssid" in GUEST_VERIFIED[band]
        data[prefix+"_ssid_writable"]=data[prefix+"_profile_writable"] and form.values.get("security")=="wpa2-psk"
        data[prefix+"_password_writable"]=data[prefix+"_ssid_writable"] and "password" in GUEST_VERIFIED[band] and form.values.get("wpa_psk")==form.values.get("wpa3")
        data[prefix+"_security_options"]=[m for m in form.security_options() if m in GUEST_SECURITY] if data[prefix+"_profile_writable"] and form.values.get("wpa_psk")==form.values.get("wpa3") and "security" in GUEST_VERIFIED[band] else []
        data[prefix+"_security_value"]=form.values.get("security")
        return data

    def change_guest_wifi(self,band,field,wanted):
        if type(band) is not int or band not in (0,1) or field not in GUEST_VERIFIED[band]:
            raise FormUnavailable("Unsupported guest Wi-Fi setting")
        path=GUEST[band]
        with self._lock:
            try:
                self.login()
                try:
                    self._check_system()
                    before={p:WifiForm.parse(self._request("GET",p),p,snapshot=True).values for p in (*WIFI,*GUEST) if p!=path}
                    fresh=WifiForm.parse(self._request("GET",path),path)
                    if fresh.values.get("ap_isolation")!="1" or fresh.values.get("security") not in GUEST_SECURITY or visible_key(fresh.values.get("wpa3")) is None:
                        raise FormError()
                    if field!="radio" and fresh.values.get("ap_enabled")!="0":raise FormError()
                    if field!="security" and fresh.values.get("security")!="wpa2-psk":raise FormError()
                    if field=="security" and (wanted not in GUEST_SECURITY or fresh.values.get("wpa_psk")!=fresh.values.get("wpa3")):raise FormError()
                    main=before[WIFI[band]]
                    if main.get("admin_state")!="1":raise FormError()
                    if field=="password":
                        if fresh.values.get("wpa_psk")!=fresh.values.get("wpa3"):raise FormError()
                        if not fresh.change("password",wanted):
                            return "unchanged"
                        fresh.values["wpa_psk"]=wanted
                        fresh.values["wpa3"]=wanted
                    elif not fresh.change("guest_radio" if field=="radio" else field,wanted):
                        return "unchanged"
                    body=fresh.payload(self._csrf,self._session_key)
                except (FormError,ValueError):
                    raise FormUnavailable("Verified secure isolated guest form unavailable") from None
                try:
                    reply=self._request("POST",path,body)
                    if re.search(r"""class=['"][^'"]*control-group[^'"]*\berror\b""",reply,re.I|re.S):raise MutationUncertain("Guest save not verified")
                    time.sleep(1.5)
                    check=WifiForm.parse(self._request("GET",path),path)
                    if not check.matches("guest_radio" if field=="radio" else field,wanted) or check.values!=fresh.values:
                        raise MutationUncertain("Guest form state differs")
                    for p,original in before.items():
                        if WifiForm.parse(self._request("GET",p),p,snapshot=True).values!=original:
                            raise MutationUncertain("Other profile differs")
                    return "verified"
                except (OntError,FormError,ValueError):
                    raise MutationUncertain("Guest save may or may not have been applied; check fresh data, never auto-retry") from None
            finally:self.logout()

    def change_wifi(self,band,field,wanted):
        """One user-initiated setting change, fresh verified form and encrypted SAVE."""
        if isinstance(field,str) and field.startswith("guest_"):return self.change_guest_wifi(band,field.removeprefix("guest_"),wanted)
        if type(band) is not int or band not in (0,1) or field not in ("radio","ssid","password","security","steering") or (field=="steering" and band!=0) or (field=="security" and (band==1 or wanted not in ("wpa2-psk","wpa2-wpa3-psk"))):
            raise FormUnavailable("Unsupported Wi-Fi setting")
        with self._lock:
            try:
                self.login()
                try:
                    self._check_system()
                    enabling=field=="steering" and wanted is True
                    if enabling:
                        first=WifiForm.parse(self._request("GET",WIFI[0]),WIFI[0])
                        if first.values.get("band_steer_enabled")=="1":return "unchanged"
                        if first.values.get("band_steer_enabled")!="0":raise FormError()
                        second=WifiForm.parse(self._request("GET",WIFI[1]),WIFI[1])
                        if not first.radio() or not second.radio():raise FormError()
                        if second.change("radio",True):
                            radio_body=second.payload(self._csrf,self._session_key)
                            try:
                                self._request("POST",WIFI[1],radio_body)
                                time.sleep(1.5)
                                if not WifiForm.parse(self._request("GET",WIFI[1]),WIFI[1]).matches("radio",True):
                                    raise MutationUncertain("5 GHz radio not verified")
                            except (OntError,FormError,ValueError):
                                raise MutationUncertain("5 GHz radio not verified") from None
                    if band==1:
                        first=WifiForm.parse(self._request("GET",WIFI[0]),WIFI[0])
                        if first.values.get("band_steer_enabled")!="0":
                            raise FormError()
                    path=WIFI[band]
                    fresh=WifiForm.parse(self._request("GET",path),path)
                    if enabling:
                        if fresh.values.get("band_steer_enabled")!="0":raise MutationUncertain("Steering changed")
                        fresh.change("radio",True)
                    if not fresh.change(field,wanted):
                        return "unchanged"
                    body=fresh.payload(self._csrf,self._session_key)
                except (FormError,ValueError):
                    raise FormUnavailable("Verified writable ONT setting unavailable") from None
                # A POST was attempted, so any lost/invalid response or
                # failed readback is uncertain, not permission to retry.
                try:
                    reply=self._request("POST",path,body)
                    if re.search(r"""class=['"][^'"]*control-group[^'"]*\berror\b""",reply,re.I|re.S):
                        raise MutationUncertain("ONT did not verify save")
                    time.sleep(1.5)
                    check=WifiForm.parse(self._request("GET",path),path)
                    if enabling:
                        second=WifiForm.parse(self._request("GET",WIFI[1]),WIFI[1],snapshot=True)
                        if not check.matches("radio",True) or not second.matches("radio",True):
                            raise MutationUncertain("Both radios must be enabled")
                    if not check.matches(field,wanted):
                        raise MutationUncertain("ONT did not verify change")
                    return "verified"
                except (OntError,FormError,ValueError):
                    raise MutationUncertain("ONT save may or may not have been applied; check fresh data, never auto-retry") from None
            finally:
                self.logout()

    def _run_native_diagnostic(self,action,target,count,size,confirmed):
        """One explicit, bounded native POST; never retry and never run from poll."""
        if confirmed is not True or not self.expected_serial or not self.expected_mac:
            raise FormUnavailable("Explicit diagnostic confirmation and configured identity required")
        try:body=diag.payload(action,target,count,size)
        except diag.DiagnosticFormError:raise FormUnavailable("Unsupported diagnostic parameters") from None
        if not self._lock.acquire(blocking=False):raise FormUnavailable("ONT is busy")
        try:
            self.login()
            self._check_system()
            deadline=time.monotonic()+diag.TIMEOUT
            def get():return self._request("GET",diag.PATH,diagnostic_deadline=deadline)
            try:
                before=get()
                if any(diag.parse_page(before,a,verify_controls=True).running for a in diag.FIELDS):
                    raise FormUnavailable("Existing diagnostic still running")
            except diag.DiagnosticFormError:
                raise FormUnavailable("Verified diagnostic form unavailable") from None
            body["CSRFtoken"]=self._csrf
            try:
                posted=diag.parse_page(self._request("POST",diag.PATH,body,diagnostic_deadline=deadline),action)
                # Actual modem returns Ongoing with cleared current result table.
                # No run ID was captured, so an immediate idle response cannot
                # establish freshness. Refuse rather than reuse old results.
                if (not posted.running or not posted.explicit_ongoing or posted.rows or posted.target_echo not in (None,target)
                        or action=="PING" and posted.summary[:2]!=(0,0)):
                    raise diag.DiagnosticFormError("Fresh diagnostic start not established")
                while time.monotonic()+diag.POLL_INTERVAL<deadline:
                    time.sleep(diag.POLL_INTERVAL)
                    current=diag.parse_page(get(),action)
                    if current.target_echo not in (None,target):raise diag.DiagnosticFormError("Diagnostic target changed")
                    if not current.running:return diag.result(current,action,target,count)
                raise diag.DiagnosticFormError("Diagnostic did not finish in time")
            except (OntError,diag.DiagnosticFormError,ValueError):
                raise MutationUncertain("Diagnostic result uncertain; do not retry automatically") from None
        finally:
            try:self.logout()
            finally:self._lock.release()

    def ping(self,target,*,count=3,size=56,confirmed=False):
        return self._run_native_diagnostic("PING",target,count,size,confirmed)

    def traceroute(self,target,*,max_hops=2,size=56,confirmed=False):
        return self._run_native_diagnostic("TRACE",target,max_hops,size,confirmed)

    def system_action(self,action,confirmed=False):
        """Maintenance commands require explicit confirmation and a fresh live button."""
        if confirmed is not True or action not in ("system_reset","system_reboot"):
            raise FormUnavailable("Explicit confirmation required")
        submitted=False
        with self._lock:
            try:
                self.login()
                try:
                    self._check_system()
                except ValueError:
                    raise FormUnavailable("Not a verified FGA2233") from None
                html=self._request("GET",RESET)
                nodes=_parse(html)
                button_id="btn-system-reset" if action=="system_reset" else "btn-system-reboot"
                button=any(n.tag in ("button","div","a","input") and n.attrs.get("id")==button_id and "disabled" not in n.attrs for n in nodes)
                form=any(n.tag=="form" and n.attrs.get("action") in (RESET,RESET.lstrip("/")) and (n.attrs.get("method") or "").lower()=="post" for n in nodes)
                if not button or not form:
                    raise FormUnavailable("The verified maintenance button was not offered")
                submitted=True
                if action=="system_reset":
                    self._factory_reset_pending=True
                else:
                    self._reboot_until=time.monotonic()+180
                try:
                    response=json.loads(self._request("POST",RESET,{"action":action,"CSRFtoken":self._csrf}))
                    if isinstance(response,dict) and (response.get("success") is True or str(response.get("status","")).lower()=="success"):
                        return "accepted"
                except (OntError,ValueError):
                    pass
                return "uncertain"
            finally:
                if submitted:
                    # Do not send further requests to a possibly reset device.
                    self._clear_session()
                else:
                    self.logout()

