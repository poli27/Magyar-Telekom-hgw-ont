"""CG3000 native DHCPv4 and ARP information, not association telemetry."""
import ipaddress
import re

def _rows(raw):
    rows=raw.get("out-body") if isinstance(raw,dict) else None
    if not isinstance(rows,list) or len(rows)>512:raise ValueError("Unverified CG3000 client table")
    return rows

def _mac(value):
    if not isinstance(value,str):return None
    mac=value.replace(":","").replace("-","").upper()
    if not re.fullmatch(r"[A-F0-9]{12}",mac) or mac in ("0"*12,"F"*12):return None
    return ":".join(mac[i:i+2] for i in range(0,12,2))

def _ip(value):
    try:addr=ipaddress.IPv4Address(value)
    except (ValueError,TypeError):return None
    return str(addr) if not(addr.is_unspecified or addr.is_multicast or addr.is_loopback) else None

def _text(value):
    if not isinstance(value,str):return None
    value=value.strip()
    return value if value and len(value)<=253 and not any(ord(c)<32 or ord(c)==127 for c in value) else None

def _duration(value):
    if not isinstance(value,str) or not re.fullmatch(r"\s*\d+\s+(?:days?|hours?|minutes?|seconds?)(?:,\s*\d+\s+(?:days?|hours?|minutes?|seconds?))*\s*",value):return None
    pieces=re.findall(r"(\d+)\s+(days?|hours?|minutes?|seconds?)",value)
    unit={"day":86400,"hour":3600,"minute":60,"second":1}
    if len({k.rstrip("s") for _,k in pieces})!=len(pieces):return None
    result=sum(int(n)*unit[k.rstrip("s")] for n,k in pieces)
    return result if result<=10**9 else None

def parse_clients(dhcp,arp):
    # DHCP lease and ARP entry do not prove that the device is online now;
    # br0 is a logical LAN bridge and does not distinguish wired from Wi-Fi.
    clients={}
    for row in _rows(dhcp):
        if not isinstance(row,dict):raise ValueError("Unverified CG3000 DHCP row")
        mac=_mac(row.get("macaddress"));ip=_ip(row.get("ipaddress"))
        if not mac or not ip:raise ValueError("Unverified CG3000 DHCP identity")
        if mac in clients:raise ValueError("Duplicate CG3000 DHCP identity")
        clients[mac]={"mac":mac,"hostname":_text(row.get("hostname")),"ipv4":ip,"interface":None,
                      "online":None,"connected_seconds":None,"expires_seconds":_duration(row.get("expires")),
                      "ipv6":None,"ipv6_link_local":None}
    for row in _rows(arp):
        if not isinstance(row,dict):raise ValueError("Unverified CG3000 ARP row")
        # Only the native br0 LAN observed for the wired test PC. Internal
        # privbr/unknown interfaces are not assumed to be customer clients.
        if row.get("interface")!="br0":continue
        mac=_mac(row.get("hw-address"));ip=_ip(row.get("ip-address"))
        if not mac or not ip:continue
        if mac in clients:
            if ip==clients[mac]["ipv4"]:clients[mac]["interface"]="br0 (LAN bridge)"
        else:
            clients[mac]={"mac":mac,"hostname":None,"ipv4":ip,"interface":"br0 (LAN bridge)",
                          "online":None,"connected_seconds":None,"expires_seconds":None,"ipv6":None,"ipv6_link_local":None}
        if len(clients)>512:raise ValueError("CG3000 client table exceeds limit")
    return list(clients.values())
