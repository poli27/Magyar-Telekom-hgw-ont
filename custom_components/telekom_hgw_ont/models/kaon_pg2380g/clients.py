"""Native PG2380G Device.Hosts.Host. read-only host map."""
from datetime import datetime
import ipaddress
import re

def _text(value,limit=253):
    if not isinstance(value,str):return None
    value=value.strip()
    return value if value and len(value)<=limit and not any(ord(c)<32 or ord(c)==127 for c in value) else None

def _mac(value):
    if not isinstance(value,str):return None
    mac=value.replace(":","").replace("-","").upper()
    if not re.fullmatch(r"[A-F0-9]{12}",mac) or mac in ("0"*12,"F"*12):return None
    return ":".join(mac[i:i+2] for i in range(0,12,2))

def _ip(value,version):
    try:addr=ipaddress.ip_address(value)
    except (ValueError,TypeError):return None
    return addr if addr.version==version and not addr.is_unspecified else None

def _addresses(row,key,version):
    nodes=row.get(key)
    if not isinstance(nodes,dict):return []
    result=[]
    for idx,node in list(nodes.items())[:64]:
        if not isinstance(idx,str) or not idx.isdigit() or not isinstance(node,dict):continue
        ip=_ip(node.get("IPAddress"),version)
        if ip and ip not in result:result.append(ip)
    primary=_ip(row.get("IPAddress"),version)
    if primary and primary not in result:result.insert(0,primary)
    return result

def _native_timestamp(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-9]{2})",value):return None
    try:datetime.fromisoformat(value)
    except ValueError:return None
    # Actual modem clock may be unsynchronized; never convert to elapsed time.
    return value

def parse_clients(raw):
    if not isinstance(raw,dict) or len(raw)>512:raise ValueError("Unverified PG2380 host map")
    result=[];seen=set()
    for idx,row in raw.items():
        if not isinstance(idx,str) or not idx.isdigit() or not isinstance(row,dict) or "Active" not in row:
            raise ValueError("Unverified PG2380 host row")
        mac=_mac(row.get("PhysAddress"));hostname=_text(row.get("HostName"))
        if mac in seen:raise ValueError("Duplicate PG2380 client identity")
        if mac:seen.add(mac)
        ips4=_addresses(row,"IPv4Address",4);ips6=_addresses(row,"IPv6Address",6)
        if not(mac or hostname or ips4 or ips6):raise ValueError("Unverified empty PG2380 host row")
        active=row["Active"];online=bool(active) if type(active) is int and active in (0,1) else None
        typ=_text(row.get("InterfaceType"),80)
        result.append({"hostname":hostname,"mac":mac,"interface":typ,"online":online,"connected_seconds":None,
                       "activity_changed_at":_native_timestamp(row.get("ActiveLastChange")),"expires_seconds":None,
                       "ipv4":", ".join(map(str,ips4)) or None,
                       "ipv6":", ".join(str(ip) for ip in ips6 if not ip.is_link_local) or None,
                       "ipv6_link_local":", ".join(str(ip) for ip in ips6 if ip.is_link_local) or None})
    return result
