"""Native F@st 3896 XMO host table, live-verified against a wired PC.

The API includes DHCP options, classification and parental control fields.
Discard all unrelated data immediately. Never persist or scan hosts.
"""
import ipaddress
import re

MAX_CLIENTS=512

def _ip(value,version):
    try:
        addr=ipaddress.ip_address(value)
    except (ValueError,TypeError):
        return None
    return addr if addr.version==version and not addr.is_unspecified else None

def _text(value,limit=253):
    if not isinstance(value,str):return None
    value=value.strip()
    return value if value and len(value)<=limit and not any(ord(c)<32 or ord(c)==127 for c in value) else None

def _mac(value):
    if not isinstance(value,str):return None
    mac=value.replace(":","").replace("-","").upper()
    if not re.fullmatch(r"[A-F0-9]{12}",mac) or mac in ("0"*12,"F"*12):return None
    return ":".join(mac[i:i+2] for i in range(0,12,2))

def _addresses(row,key,version):
    values=row.get(key)
    if not isinstance(values,list):return []
    result=[]
    for item in values[:64]:
        if not isinstance(item,dict) or item.get("Active") is not True:continue
        ip=_ip(item.get("IPAddress"),version)
        if ip is not None and ip not in result:result.append(ip)
    return result

def parse_clients(raw):
    if not isinstance(raw,list) or len(raw)>MAX_CLIENTS:raise ValueError("Unverified F3896 host table")
    rows=[];seen=set()
    for row in raw:
        if not isinstance(row,dict) or "Active" not in row or not isinstance(row.get("Active"),bool):
            raise ValueError("Unverified F3896 host row")
        if row.get("InterfaceType")=="USB":continue
        mac=_mac(row.get("PhysAddress"))
        hostname=_text(row.get("HostName"))
        ips4=_addresses(row,"IPv4Addresses",4)
        primary=_ip(row.get("IPAddress"),4)
        if primary and primary not in ips4:ips4.insert(0,primary)
        ips6=_addresses(row,"IPv6Addresses",6)
        primary6=_ip(row.get("IPAddress"),6)
        if primary6 and primary6 not in ips6:ips6.insert(0,primary6)
        if not (mac or ips4 or ips6):
            if row["Active"] is False:continue
            raise ValueError("Unverified empty F3896 host row")
        if mac in seen:raise ValueError("Duplicate F3896 host identity")
        if mac is not None:seen.add(mac)
        typ=_text(row.get("InterfaceType"),80)
        layer=_text(row.get("Layer1Interface"),160)
        # Native layer reference is diagnostic, not inferred Wi-Fi association.
        if layer:
            match=re.fullmatch(r"Device/Ethernet/Interfaces/Interface\[(PHY[0-9]+)\]",layer)
            if match and typ=="Ethernet":typ+=" ("+match.group(1)+")"
        expires=row.get("LeaseTimeRemaining")
        if type(expires) is not int or expires<0:expires=None
        # Lease start is not association time. ActiveLastChange was blank live.
        rows.append({"hostname":hostname,"ipv4":", ".join(map(str,ips4)) or None,"mac":mac,"interface":typ,
                     "online":row["Active"],"connected_seconds":None,"expires_seconds":expires,
                     "ipv6":", ".join(str(ip) for ip in ips6 if not ip.is_link_local) or None,
                     "ipv6_link_local":", ".join(str(ip) for ip in ips6 if ip.is_link_local) or None})
    return rows
