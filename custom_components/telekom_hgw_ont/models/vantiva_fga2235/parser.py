"""Parse only verified FGA2235 web GUI fields; no raw HTML or secrets returned."""
from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
import math
import ipaddress
import re
from typing import Any

_VOID = set("area base br col embed hr img input link meta param source track wbr".split())

@dataclass
class _Node:
    tag: str
    attrs: dict[str, str | None] = field(default_factory=dict)
    parent: "_Node | None" = field(default=None,repr=False)
    children: list[Any] = field(default_factory=list,repr=False)

    def has_class(self, name):
        return name in (self.attrs.get("class") or "").split()

    def descendants(self):
        for node in self.children:
            if isinstance(node, _Node):
                yield node
                yield from node.descendants()

    def text(self):
        return " ".join(self._pieces()).strip()

    def _pieces(self):
        for part in self.children:
            if isinstance(part,str):
                if part.strip():
                    yield part.strip()
            elif part.tag not in ("script","style"):
                yield from part._pieces()

class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, dict(attrs), self.current)
        self.current.children.append(node)
        if tag not in _VOID:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag,attrs)
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        cur = self.current
        while cur is not self.root:
            if cur.tag == tag:
                self.current = cur.parent
                return
            cur = cur.parent

    def handle_data(self, data):
        self.current.children.append(data)

def _parse(html):
    t = _Tree()
    t.feed(html)
    return list(t.root.descendants())

def _label_key(s):
    return re.sub(r"\s+"," ",s.strip().rstrip(":")).casefold()

def _normalize_text(value):
    if value is None:
        return None
    v = str(value).strip()
    if not v or v.casefold() in ("--","-","n/a","na","none","unknown","not available"):
        return None
    return v[:255]

def _number(value):
    if not isinstance(value, (str,int,float)):
        return None
    m = re.fullmatch(r"\s*([-+]?\d+(?:[.,]\d+)?)\s*(?:%|dBm|mA|V|C|°C|bytes|B)?\s*",str(value),re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",","."))
    return int(n) if math.isfinite(n) and n.is_integer() else n if math.isfinite(n) else None

def _power(value):
    n = _number(value)
    return None if n is None or n <= -90 else n

def _boolean_text(value):
    if value is True:
        return "Bekapcsolva"
    if value is False:
        return "Kikapcsolva"
    if value is None:
        return None
    value = str(value).strip().lower()
    if value in ("1","true","on","enabled","enable","up","active","checked"):
        return "Bekapcsolva"
    if value in ("0","false","off","disabled","disable","down","inactive","unchecked"):
        return "Kikapcsolva"
    return None

def _duration(value):
    if value is None:
        return None
    v = str(value).strip()
    m = re.fullmatch(r"(\d+):(\d{1,2}):(\d{1,2}):(\d{1,2})",v)
    if m:
        d,h,mn,s=map(int,m.groups())
        return (d*86400+h*3600+mn*60+s) if h<24 and mn<60 and s<60 else None
    m = re.fullmatch(r"(\d+):(\d{2}):(\d{2})",v)
    if m:
        h,mn,s=map(int,m.groups())
        return h*3600+mn*60+s if mn<60 and s<60 else None
    pattern = r"(\d+)\s*(weeks?|days?|hours?|minutes?|seconds?)"
    matches = re.findall(pattern,v.casefold())
    if not matches or re.sub(pattern,"",v.casefold()).strip(" ,"):
        return None
    units = {"week":604800,"day":86400,"hour":3600,"minute":60,"second":1}
    return sum(int(num)*units[word.rstrip("s")] for num,word in matches)

def _pairs(html, permitted):
    """Match permitted labels to the adjacent read-only simple-desc field only."""
    nodes = _parse(html)
    wanted = {_label_key(label):key for label,key in permitted.items()}
    out = {}
    for node in nodes:
        if node.tag != "label" or not node.has_class("control-label"):
            continue
        key = wanted.get(_label_key(node.text()))
        if key is None:
            continue
        parent = node.parent
        while parent is not None and parent.tag != "root":
            labels = [x for x in parent.descendants() if x.tag=="label" and x.has_class("control-label")]
            spans = [x for x in parent.descendants() if x.has_class("simple-desc")]
            if len(labels)>1:
                break
            if len(labels)==1 and len(spans)==1:
                out[key] = spans[0].text().strip()
                break
            parent = parent.parent
    return out

def _form(html, permitted):
    nodes = _parse(html)
    out={}
    for node in nodes:
        name=node.attrs.get("name")
        key=permitted.get(name)
        if not key:
            continue
        if node.tag=="input":
            typ=(node.attrs.get("type") or "").lower()
            if typ=="password":
                continue
            if typ in ("checkbox","radio"):
                if typ=="radio" and "checked" not in node.attrs:
                    continue
                val = ("checked" in node.attrs) if typ=="checkbox" else node.attrs.get("value")
                out[key]=val
            elif key not in out:
                out[key]=node.attrs.get("value")
        elif node.tag=="select":
            choices=[x for x in node.descendants() if x.tag=="option"]
            selected=[x for x in choices if "selected" in x.attrs]
            if choices:
                opt=(selected or choices)[0]
                out[key]=opt.text().strip() or opt.attrs.get("value")
        elif node.tag=="textarea":
            out[key]=node.text()
    return out

_SYSTEM={
    "Product Name":"model", "Product Vendor":"vendor", "Manufacturer Name":"manufacturer_name",
    "Software Version":"software_version", "Firmware Version":"firmware",
    "Firmware OID":"firmware_oid","Bootloader Version":"bootloader","Bootloader OID":"bootloader_oid",
    "Hardware Version":"hardware_version","Uptime since last reboot":"uptime",
    "Memory Usage":"memory_usage","CPU Usage":"cpu_usage","Reboot Cause":"reboot_cause",
    "Production SN":"production_serial","Serial Number":"serial","MAC Address":"mac",
}
_GPON={
    "Link Status":"pon_status","Optical Transceiver Type":"optical_type",
    "Tx Power [dBm]":"tx_power","Rx RSSI [dBm]":"rx_power",
    "Tx Laser Bias [mA]":"bias_current","Device Vcc [V]":"voltage",
    "Device Temperature [C]":"temperature","Serial Number":"gpon_serial",
}
_INTERNET={
    "Status":"wan_status","IPv4 address":"wan_ipv4","Gateway":"wan_gateway","Online Duration":"wan_uptime",
    "Discard":"wan_discard","Broadcast":"wan_broadcast","Multicast":"wan_multicast","Unicast":"wan_unicast",
    "Packets":"wan_packets","Errors":"wan_errors","Bytes":"wan_bytes",
}
_LAN={
    "localdevIP":"lan_ipv4","localdevmask":"lan_mask","dhcpv6State":"dhcpv6_status","dhcpv4State":"dhcpv4_status",
    "dnsServer":"dns","dhcpStartAddresslan":"dhcp_start","dhcpEndAddresslan":"dhcp_end","leaseTimelan":"dhcp_lease",
}
_WIFI={
    "admin_state":"status", "ap_enabled":"ap_status", "ssid":"ssid", "security":"security",
    "band_steer_enabled":"steering","bandwidth":"bandwidth","standard":"standard","requested_channel":"requested_channel","wps_enabled":"wps",
    "ap_broadcast_ssid":"broadcast","ap_isolation":"isolation","mode":"mode",
    "channelwidth20":"channel_width20","channelwidth40":"channel_width40","channelwidth160":"channel_width160",
}
_DIAG={
    "WAN Enable":"wan_enable","WAN Available":"wan_available","PPP status":"ppp_status",
    "IP Version 4 Address":"diag_ipv4","IP Version 6 Address":"wan_ipv6","Next Hop Ping":"next_hop_ping",
}
_NUM={"rx_power","tx_power","bias_current","voltage","temperature","memory_usage","cpu_usage",
      "wan_discard","wan_broadcast","wan_multicast","wan_unicast","wan_packets","wan_errors","wan_bytes"}

def parse_system(html):
    raw=_pairs(html,_SYSTEM)
    result={k:_duration(v) if k=="uptime" else _number(v) if k in _NUM else _normalize_text(v) for k,v in raw.items()}
    # Exact authenticated native manufacturer label; Magenta Home Box alone is ambiguous.
    if result.get("manufacturer_name")!="FGA2235" or result.get("vendor")!="Technicolor" or result.get("model")!="Magenta Home Box":
        raise ValueError("Not a FGA2235 system page")
    serial=result.get("serial")
    production=result.get("production_serial")
    if not isinstance(production,str) or not re.fullmatch(r"[A-Z0-9]{10,11}",production):raise ValueError("Unverified FGA2235 production serial")
    mac=result.get("mac")
    if not isinstance(serial,str) or not re.fullmatch(r"[0-9A-F]{16}",serial):
        raise ValueError("Unverified FGA2235 serial")
    if not isinstance(mac,str) or not re.fullmatch(r"(?:[A-Fa-f0-9]{2}[:-]){5}[A-Fa-f0-9]{2}|[A-Fa-f0-9]{12}",mac):
        raise ValueError("Unverified FGA2235 MAC")
    result["mac"]=mac.replace("-","").replace(":","").upper()
    result["model"]="FGA2235MAG"
    return result

def parse_gpon(html):
    raw=_pairs(html,_GPON)
    if "pon_status" not in raw:
        raise ValueError("No GPON status")
    return {k:_power(v) if k in ("rx_power","tx_power") else _number(v) if k in _NUM else _normalize_text(v) for k,v in raw.items()}

def _counter(value, is_bytes=False):
    if not isinstance(value,str):
        return None
    if not is_bytes:
        m=re.fullmatch(r"\s*([0-9][0-9,]*)\s*(?:packets?)?\s*",value,re.I)
        return int(m.group(1).replace(",","")) if m else None
    m=re.fullmatch(r"\s*([0-9]+(?:[.,][0-9]+)?)\s*([kmgt]?i?b|bytes?)?\s*",value,re.I)
    if not m:
        return None
    n=float(m.group(1).replace(",","."))
    units={"b":1,"byte":1,"bytes":1,"kb":1_000,"mb":1_000_000,"gb":1_000_000_000,"tb":1_000_000_000_000,
           "kib":1024,"mib":1024**2,"gib":1024**3,"tib":1024**4}
    return round(n*units[(m.group(2) or "b").lower()])

def _directional_counters(html):
    labels={k.casefold():v for k,v in _INTERNET.items() if v in _NUM}
    result={}
    for span in _parse(html):
        label=(span.attrs.get("id") or "").strip().casefold()
        prefix=labels.get(label)
        if not prefix or not span.has_class("simple-desc"):
            continue
        chunks={"tx":[],"rx":[]}
        current=None
        def walk(node):
            nonlocal current
            for child in node.children:
                if isinstance(child,str):
                    if current:
                        chunks[current].append(child.strip())
                else:
                    if child.has_class("icon-upload"):
                        current="tx"
                        result[prefix+"_tx"]=None
                    elif child.has_class("icon-download"):
                        current="rx"
                        result[prefix+"_rx"]=None
                    else:
                        walk(child)
        walk(span)
        for side,values in chunks.items():
            key=prefix+"_"+side
            if key in result:
                result[key]=_counter(" ".join(values),prefix=="wan_bytes")
    return result

def parse_internet(html):
    raw=_pairs(html,_INTERNET)
    result={k:_duration(v) if k=="wan_uptime" else _number(v) if k in _NUM else _normalize_text(v) for k,v in raw.items() if k not in _NUM}
    result.update(_directional_counters(html))
    return result

def parse_interfaces(html):
    result={}
    for row in _parse(html):
        if row.tag!="tr":
            continue
        cols={str(cell.attrs.get("data-title","")).lower():cell.text() for cell in row.descendants() if cell.tag=="td"}
        name=cols.get("interface","").strip()
        match=re.fullmatch(r"Port\s+([1-9][0-9]?)",name,re.I)
        if match:
            prefix="net_port"+match.group(1)
        elif re.fullmatch(r"WiFi[- ]*2[.,]4\s*GHz",name,re.I):
            prefix="net_wifi24"
        elif re.fullmatch(r"WiFi[- ]*5\s*GHz",name,re.I):
            prefix="net_wifi5"
        elif name.casefold()=="wan":
            prefix="net_wan"
        else:
            continue
        status=cols.get("connected status","")
        # Connection status is independent of observed management/beacon traffic.
        if status:
            if re.search(r"not\s+connected",status,re.I):
                result[prefix+"_status"]="Not connected"
            elif re.search(r"\bconnected\b",status,re.I):
                result[prefix+"_status"]="Connected"
            else:
                result[prefix+"_status"]=_normalize_text(status)
            speed=re.search(r"(\d+(?:[.,]\d+)?)\s*(Gbps|Mbps|Kbps)",status,re.I)
            result[prefix+"_speed"]=float(speed.group(1).replace(",","."))*{"gbps":1000,"mbps":1,"kbps":.001}[speed.group(2).lower()] if speed else None
        for field in ("rx bytes","tx bytes","rx packets","tx packets","rx errors","tx errors"):
            if field in cols:
                result[prefix+"_"+field.replace(" ","_")]=_counter(cols[field],"bytes" in field)
    return result

def parse_lan(html):
    raw=_form(html,_LAN)
    return {k:_boolean_text(v) if k in ("dhcpv4_status","dhcpv6_status") else _normalize_text(v) for k,v in raw.items()}

def parse_wifi(html,prefix):
    raw=_form(html,_WIFI)
    raw.update(_pairs(html,{"Current channel":"channel","Frequency band":"frequency_band","Speed":"speed"}))
    result={}
    for k,v in raw.items():
        key=prefix+("_"+k)
        if k in ("status","ap_status","steering","wps","broadcast","isolation"):
            result[key]=_boolean_text(v)
        elif k=="channel":
            result[key]=_number(v)
        else:
            result[key]=_normalize_text(v)
    return result

def parse_diagnostics(html):
    return {k:_normalize_text(v) for k,v in _pairs(html,_DIAG).items()}


# Authenticated native FGA2235 Devices -> IPv6 devices modal. The live
# firmware exposes the IPv4, IPv6 and link-layer device list in this table.
# Do not infer presence from DHCP leases or probe client addresses.
_CLIENT_HEADERS=("status","hostname","ipv4","mac address","interface",
                 "connected time","expires in","ipv6","ipv6 link local addr",
                 "priority","priority")
_MAX_CLIENTS=512

def _client_ip(value,version):
    try:
        addr=ipaddress.ip_address(value.strip())
    except (ValueError,TypeError,AttributeError):return None
    return str(addr) if addr.version==version and not addr.is_unspecified else None

def _client_mac(value):
    if not isinstance(value,str):return None
    v=value.strip().replace(":","").replace("-","")
    return ":".join(v[i:i+2].upper() for i in range(0,12,2)) if re.fullmatch(r"[a-fA-F0-9]{12}",v) and v!="000000000000" and v.lower()!="ffffffffffff" else None

def _client_text(value,limit=120):
    v=_normalize_text(value)
    if not v or len(v)>limit or any(ord(c)<32 or ord(c)==127 for c in v):return None
    return v

def parse_clients(html):
    """Return sanitized native table rows, or raise on an unrecognized page.

    Native green status is verified live against a wired PC. Other colors
    are not interpreted as online/offline without independent evidence.
    Only exact table headers and the observed cell layout are accepted.
    """
    matches=[]
    for table in _parse(html):
        if table.tag!="table":continue
        headers=tuple(_label_key(c.text()) for c in table.descendants() if c.tag=="th")
        if headers==_CLIENT_HEADERS:matches.append(table)
    if len(matches)!=1:raise ValueError("Unverified FGA2235 device table")
    rows=[]; seen=set()
    for tr in matches[0].descendants():
        if tr.tag!="tr":continue
        cols=[cell for cell in tr.descendants() if cell.tag=="td"]
        if not cols:continue
        if len(cols)!=len(_CLIENT_HEADERS) or any("data-title" not in cell.attrs for cell in cols):
            raise ValueError("Unverified FGA2235 client row")
        values=[c.text().strip() for c in cols]
        lights=[c for c in cols[0].descendants() if c.has_class("light")]
        online=True if len(lights)==1 and lights[0].has_class("green") else None
        hostname=_client_text(values[1],253)
        ipv4=_client_ip(values[2],4)
        mac=_client_mac(values[3])
        ipv6=_client_ip(values[7],6)
        ipv6_link_local=_client_ip(values[8],6)
        if not (hostname or ipv4 or mac or ipv6 or ipv6_link_local):
            raise ValueError("Unverified empty FGA2235 client row")
        # A duplicate MAC is ambiguous; do not inflate the connected count.
        if mac is not None and mac in seen:
            raise ValueError("Duplicate FGA2235 client identity")
        if mac is not None:seen.add(mac)
        rows.append({"hostname":hostname,"ipv4":ipv4,"mac":mac,"interface":_client_text(values[4]),
                     "online":online,"connected_seconds":_duration(values[5]),"expires_seconds":_duration(values[6]),
                     "ipv6":ipv6,"ipv6_link_local":ipv6_link_local})
        if len(rows)>_MAX_CLIENTS:raise ValueError("FGA2235 client table exceeds limit")
    return rows
