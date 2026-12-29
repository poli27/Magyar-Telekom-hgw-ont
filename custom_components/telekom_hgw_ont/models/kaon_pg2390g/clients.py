"""Native PG2390 device-list, live-verified wired and inactive Wi-Fi rows."""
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

def parse_clients(raw):
    if not isinstance(raw,list) or len(raw)>512:raise ValueError("Unverified PG2390 device list")
    result=[];seen=set()
    for row in raw:
        if not isinstance(row,dict) or not isinstance(row.get("ipAddress"),list) or "active" not in row:
            raise ValueError("Unverified PG2390 client row")
        mac=_mac(row.get("macAddress")); hostname=_text(row.get("hostName"))
        if mac in seen:raise ValueError("Duplicate PG2390 client identity")
        if mac:seen.add(mac)
        address=[]
        for value in row["ipAddress"][:64]:
            if not isinstance(value,str):continue
            try:ip=ipaddress.ip_address(value)
            except ValueError:continue
            if not ip.is_unspecified and ip not in address:address.append(ip)
        if not(mac or hostname or address):raise ValueError("Unverified empty PG2390 client row")
        active=row["active"]
        online=bool(active) if type(active) is int and active in (0,1) else None
        lease=row.get("remainingLease")
        if type(lease) is not int or lease<0:lease=None
        typ=_text(row.get("interfaceType"),80)
        # Native description may be absent, never infer connection time from DHCP.
        result.append({"hostname":hostname,"mac":mac,"interface":typ,"online":online,"connected_seconds":None,
                       "expires_seconds":lease,"ipv4":", ".join(str(ip) for ip in address if ip.version==4) or None,
                       "ipv6":", ".join(str(ip) for ip in address if ip.version==6 and not ip.is_link_local) or None,
                       "ipv6_link_local":", ".join(str(ip) for ip in address if ip.version==6 and ip.is_link_local) or None})
    return result
