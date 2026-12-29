"""CG3006 native leased_devices table. No association state or lease times."""
import re
import ipaddress

def parse_clients(raw):
    result=raw.get("result") if isinstance(raw,dict) else None
    rows=result.get("leased_devices") if isinstance(result,dict) else None
    if not isinstance(rows,list) or len(rows)>512:raise ValueError("Unverified CG3006 leased device table")
    out=[];seen=set()
    for row in rows:
        if not isinstance(row,dict):raise ValueError("Unverified CG3006 client row")
        mac=row.get("mac")
        if not isinstance(mac,str):raise ValueError("Native MAC missing")
        mac=mac.replace(":","").replace("-","").upper()
        if not re.fullmatch(r"[A-F0-9]{12}",mac) or mac in ("0"*12,"F"*12) or mac in seen:raise ValueError("Unverified CG3006 client identity")
        seen.add(mac)
        try:ip=ipaddress.ip_address(row.get("ip"))
        except (ValueError,TypeError):raise ValueError("Unverified CG3006 client address") from None
        if ip.is_unspecified or ip.is_multicast or ip.is_loopback:raise ValueError("Unverified CG3006 client address")
        name=row.get("name")
        if not isinstance(name,str) or not name.strip() or len(name)>253 or any(ord(c)<32 or ord(c)==127 for c in name):name=None
        out.append({"hostname":name,"mac":":".join(mac[i:i+2] for i in range(0,12,2)),
                    "ipv4":str(ip) if ip.version==4 else None,"ipv6":str(ip) if ip.version==6 and not ip.is_link_local else None,
                    "ipv6_link_local":str(ip) if ip.version==6 and ip.is_link_local else None,"interface":None,
                    "online":None,"connected_seconds":None,"expires_seconds":None})
    return out
