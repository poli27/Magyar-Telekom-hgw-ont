"""Bounded public-only model hints, never send credentials or follow redirects."""
from __future__ import annotations

from hashlib import sha256
from hmac import compare_digest
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from ipaddress import IPv4Address, IPv4Network
from time import monotonic
from dataclasses import dataclass
import re
import ssl
import socket

from .support_log import classify

LOCAL = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
PATHS = ("/", "/2.0/gui/", "/2.0/gui/login/")
SCRIPT = "/2.0/gui/login/js/config-login.js"
CABLE_SCRIPT = "/2.0/gui/js/config.js?f4f2db829c4cd1c4"
_CABLE_ASSET = re.compile(r"/2\.0/gui/js/config\.js(?:\?[a-fA-F0-9]{8,64})?\Z")
SRP_SCRIPT = "/js/srp-min.js"
CABLE_HASH = "3a093dc8cbe9ad939661de213984949e95f1c41fa0fefb9dc088ff2e7396b07f"
MAX_BODY = 262144
_PATTERNS = {
    "sagemcom_fast3896": r"\bf[ a@4]st[ -]*3896(?:_magyar)?\b",
    "technicolor_fga2233": r"\bfga[ -]*2233(?:mag)?\b",
    "kaon_cg3000": r"\bcg[ -]*3000\b",
    "sagemcom_fast5670": r"\bf[ a@4]st[ -]*5670(?:[ -]*(?:mt|ax))?\b",
    "kaon_cg3006": r"\bcg[ -]*3006\b",
    "kaon_pg2380g": r"\bpg[ -]*2380g\b",
    "kaon_pg2390g": r"\bpg[ -]*2390g\b",
    "sagemcom_fast5655v2": r"\bf[ a@4]st[ -]*5655[ -]*v[ -]*2(?:[ -]*ac)?\b",
    "vantiva_fga2235": r"\bfga[ -]*2235(?:mag)?\b",
}


class ProbeError(Exception):
    def __init__(self,message="Public modem interface unavailable",reason=None):
        super().__init__(message)
        self.support_reason=reason


class PinChanged(ProbeError):
    pass


@dataclass(frozen=True)
class Evidence:
    models: frozenset[str]
    srp: bool = False
    fingerprint: str | None = None
    failure: str | None = None
    responded: bool | None = None

    @property
    def conflict(self):
        return len(self.models) > 1

    @property
    def model(self):
        return next(iter(self.models)) if len(self.models) == 1 else None


def private_ipv4(host):
    try:
        addr = IPv4Address(host)
        return isinstance(host, str) and host == str(addr) and any(addr in subnet for subnet in LOCAL)
    except (ValueError, TypeError):
        return False


def explicit(text):
    return {name for name, regex in _PATTERNS.items() if re.search(regex, text or "", re.I)}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = False
        self.text = ""
        self.models = set()
        self.csrf = False
        self.srp_asset = False
        self.cable_scripts = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "title":
            self.title = True
        if tag == "meta":
            name = (values.get("name") or "").lower()
            if name in ("model", "modelname", "device-model", "product-name", "productname"):
                self.models.update(explicit(values.get("content") or ""))
            if name == "csrftoken" and values.get("content"):
                self.csrf = True
        if tag == "script":
            src=values.get("src") or ""
            if src.split("?")[0] in (SRP_SCRIPT, "js/srp-min.js"):
                self.srp_asset=True
            if len(self.cable_scripts)<4 and len(src)<=128 and (
               src.startswith("/2.0/gui/js/config.js") or src.startswith("js/config.js")
               or src.startswith("../js/config.js")):
                self.cable_scripts.append(src)

    def handle_endtag(self, tag):
        if tag == "title":
            self.models.update(explicit(self.text[:240]))
            self.title = False
            self.text = ""

    def handle_data(self, data):
        if self.title and len(self.text) < 240:
            self.text += data[:240]


def public_page(body):
    p = Page()
    p.feed(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
    return p


def cable_assets(page,path):
    """Canonical native config.js only, with optional hex cache-buster."""
    result=[]
    for src in page.cable_scripts:
        if src.startswith("/2.0/gui/js/config.js"):
            candidate=src
        elif path=="/2.0/gui/" and src.startswith("js/config.js"):
            candidate="/2.0/gui/"+src
        elif path=="/2.0/gui/login/" and src.startswith("../js/config.js"):
            candidate="/2.0/gui/"+src[3:]
        else:
            continue
        if _CABLE_ASSET.fullmatch(candidate) and candidate not in result:
            result.append(candidate)
    return result


def script_model(body):
    if not body:
        return set()
    source = body.decode("utf-8", "replace")
    if all(s in source for s in ("LoginController", "anon.login", "Sagemcom")):
        return {m for m in explicit(source) if m.startswith("sagemcom_") and
                (m == "sagemcom_fast3896" or "GPON" in source.upper())}
    return set()


def _context():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def discover_pin(host):
    if not private_ipv4(host):
        raise ProbeError("Private IPv4 required")
    try:
        with socket.create_connection((host, 443), timeout=5) as raw:
            raw.settimeout(5)
            with _context().wrap_socket(raw, server_hostname=host) as sock:
                cert = sock.getpeercert(binary_form=True)
                if not cert:
                    raise ProbeError("Certificate unavailable")
                return sha256(cert).hexdigest()
    except (OSError, ssl.SSLError) as err:
        raise ProbeError("HTTPS certificate unavailable",classify(err)) from None


def read_public(host, port, path, deadline, pin=None, *, source_address=None):
    cable_asset=port==443 and isinstance(path,str) and _CABLE_ASSET.fullmatch(path)
    if not private_ipv4(host) or port not in (80,443) or (path not in (*PATHS,SCRIPT,SRP_SCRIPT) and not cable_asset and not (port==443 and path=="/login")):
        raise ProbeError("Unsupported public query")
    seconds = min(1.5, deadline - monotonic())
    if seconds <= 0:
        raise ProbeError("Public probe deadline","timeout")
    if source_address is not None and not private_ipv4(source_address):
        raise ProbeError("Private IPv4 source required")
    bind = {"source_address":(source_address,0)} if source_address is not None else {}
    conn = HTTPSConnection(host, port, timeout=seconds, context=_context(), **bind) if port == 443 else HTTPConnection(host, port, timeout=seconds, **bind)
    try:
        conn.connect()
        if port == 443:
            cert = conn.sock.getpeercert(binary_form=True)
            observed = sha256(cert).hexdigest() if cert else None
            if pin and (not observed or not compare_digest(pin, observed)):
                raise PinChanged("Certificate changed during public probe")
        else:
            observed = None
        conn.request("GET", path, headers={"Accept-Encoding": "identity", "Connection": "close"})
        res = conn.getresponse()
        if res.status != 200 or res.getheader("Content-Encoding", "identity").lower() != "identity":
            return None, observed
        body=bytearray()
        while True:
            if monotonic()>=deadline:
                raise ProbeError("Public probe deadline","timeout")
            chunk=res.read1(min(4096,MAX_BODY+1-len(body)))
            if not chunk:break
            body+=chunk
            if len(body)>MAX_BODY:raise ProbeError("Oversized public page")
        return bytes(body), observed
    except (OSError, HTTPException, ssl.SSLError) as err:
        raise ProbeError("Public modem interface unavailable",classify(err)) from None
    finally:
        conn.close()


def probe(host, *, source_address=None, ports=(443,80), deadline=None):
    """Scan only one explicitly supplied private host, known paths, no credentials."""
    if not private_ipv4(host):
        raise ProbeError("Private IPv4 required")
    if source_address is not None and not private_ipv4(source_address):
        raise ProbeError("Private IPv4 source required")
    if not isinstance(ports,tuple) or not ports or len(ports)>2 or any(port not in (80,443) for port in ports):
        raise ProbeError("Unsupported public ports")
    local_deadline = monotonic() + 8
    deadline = local_deadline if deadline is None else min(deadline,local_deadline)
    def read(target,port,path,until,pin=None):
        if source_address is None:return read_public(target,port,path,until,pin)
        return read_public(target,port,path,until,pin,source_address=source_address)
    found = set()
    srp = False
    pin = None
    responded=False
    failures=set()
    cable_checked=set()
    for port in ports:
        for path in PATHS:
            if monotonic() >= deadline:
                break
            try:
                body, observed = read(host, port, path, deadline, pin if port == 443 else None)
                responded=True
                if observed:
                    pin = observed
                # T12 redirects to /login. Probe only a TLS interface that
                # already supplied a certificate and no exact root identity.
                if port==443 and path=="/" and pin and body is None:
                    try:
                        login,observed_login=read(host,port,"/login",deadline,pin)
                        if observed_login and observed_login!=pin:raise PinChanged("Certificate changed during public probe")
                        if login is not None and public_page(login).models=={"kaon_pg2380g"}:
                            found.add("kaon_pg2380g")
                    except PinChanged:raise
                    except ProbeError:pass
                if body is None:
                    continue
                page = public_page(body)
                # HTTP-only supported models must not be inferred from HTTPS title.
                if port == 80:
                    found.update(page.models.intersection({"sagemcom_fast5670","sagemcom_fast5655v2"}))
                else:
                    found.update(page.models.difference({"sagemcom_fast5670","sagemcom_fast5655v2"}))
                    if path == "/" and page.csrf:
                        if page.srp_asset:
                            srp=True
                        else:
                            try:
                                script,_=read(host,port,SRP_SCRIPT,deadline,pin)
                                lower=(script or b"").lower()
                                if b"ac6bdb" in lower and b"aff73" in lower and b"sha256" in lower:
                                    srp=True
                            except PinChanged:raise
                            except ProbeError:pass
                if port==443 and pin and b"sagemcom" in body.lower():
                    assets=cable_assets(page,path)
                    # Preserve the older exact literal marker even if not in
                    # a script tag. Hash identity is still mandatory.
                    if path=="/2.0/gui/" and b"js/config.js?f4f2db829c4cd1c4" in body and CABLE_SCRIPT not in assets:
                        assets.append(CABLE_SCRIPT)
                    for asset in assets:
                        if asset in cable_checked or len(cable_checked)>=2 or monotonic()>=deadline:
                            continue
                        cable_checked.add(asset)
                        try:
                            script,_=read(host,port,asset,deadline,pin)
                            if script and sha256(script).hexdigest()==CABLE_HASH:
                                found.add("sagemcom_fast3896")
                                break
                        except PinChanged:raise
                        except ProbeError:pass
                if b"config-login.js" in body and b"Sagemcom" in body:
                    try:
                        script, _ = read(host, port, SCRIPT, deadline, pin if port==443 else None)
                        candidates = script_model(script)
                        found.update(candidates.intersection({"sagemcom_fast3896"} if port==443 else {"sagemcom_fast5670","sagemcom_fast5655v2"}))
                    except PinChanged:raise
                    except ProbeError:pass
            except PinChanged:
                raise
            except (ProbeError, ValueError) as err:
                failures.add(classify(err))
                continue
        if len(found)>1:
            break
    if srp and found-{"technicolor_fga2233","vantiva_fga2235"}:
        # Conflicting protocol evidence is not a candidate.
        raise ProbeError("Conflicting modem interface")
    failure=next(iter(failures)) if not responded and len(failures)==1 else "connection" if not responded and failures else None
    return Evidence(frozenset(found), srp, pin, failure, responded)


def first_use_pin(host, observed=None):
    a=discover_pin(host)
    b=discover_pin(host)
    if not compare_digest(a,b) or observed is not None and not compare_digest(a,observed):
        raise PinChanged("Certificate changed during initial verification")
    return a
