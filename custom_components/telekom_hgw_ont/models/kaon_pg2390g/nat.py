"""Conservative LAN port-forwarding validation and sanitized mapping view."""
from __future__ import annotations
import ipaddress,re
class NatError(Exception):pass

def _int(v):
    if isinstance(v,bool):return None
    if isinstance(v,int):return v
    if isinstance(v,str) and re.fullmatch(r"[0-9]{1,5}",v):return int(v)
    return None

def _bool(v):
    if v in (1,"1",True):return True
    if v in (0,"0",False):return False
    return None

def parse_mappings(raw):
    if not isinstance(raw,dict):return None
    rows=[]
    for id,row in raw.items():
        if not isinstance(id,str) or not re.fullmatch(r"[1-9][0-9]{0,8}",id) or not isinstance(row,dict):return None
        mapping={"id":id}
        for key,target in (("ExternalPort","external_port"),("ExternalPortEndRange","external_end"),("InternalPort","internal_port")):
            n=_int(row.get(key))
            if n is not None and 0<=n<=65535:mapping[target]=n
        for key,target in (("Description","description"),("InternalClient","internal_client"),("Protocol","protocol"),("Status","status"),("Origin","origin"),("Interface","interface"),("RemoteHost","remote_host"),("Alias","alias")):
            v=row.get(key)
            if isinstance(v,str):mapping[target]=v[:255]
        enable=_bool(row.get("Enable"))
        if enable is not None:mapping["enabled"]=enable
        rows.append(mapping)
    return rows

def valid_lan_target(value,lan_ip,lan_mask):
    try:
        lan=ipaddress.IPv4Address(lan_ip)
        net=ipaddress.IPv4Network((str(lan),str(lan_mask)),strict=False)
        dest=ipaddress.IPv4Address(value)
    except (ValueError,TypeError):
        raise NatError("Verified LAN subnet and destination IPv4 required") from None
    if dest not in net or dest in (lan,net.network_address,net.broadcast_address) or not any(dest in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise NatError("Destination must be a different private host within local LAN subnet")
    return str(dest)

def valid_dmz(data,lan_ip,lan_mask):
    if not isinstance(data,dict) or type(data.get("enabled")) is not bool or not isinstance(data.get("destination"),str):
        raise NatError("Invalid DMZ parameters")
    enabled=data["enabled"];destination=data["destination"].strip()
    if destination:
        destination=valid_lan_target(destination,lan_ip,lan_mask)
    elif enabled:
        raise NatError("Enabled DMZ requires a valid local destination")
    return {"enabled":enabled,"destination":destination}

def valid_rule(data,lan_ip,lan_mask):
    if not isinstance(data,dict):raise NatError("Invalid mapping")
    dest=valid_lan_target(data.get("internal_client"),lan_ip,lan_mask)
    external=_int(data.get("external_port"));internal=_int(data.get("internal_port"))
    if external is None or internal is None or not 1<=external<=65535 or not 1<=internal<=65535:raise NatError("Invalid port")
    p=data.get("protocol");description=data.get("description","")
    if p not in ("TCP","UDP") or not isinstance(description,str) or not 1<=len(description)<=64 or any(ord(c)<32 or ord(c)==127 for c in description):raise NatError("Invalid rule details")
    return {"internal_client":str(dest),"external_port":external,"internal_port":internal,"protocol":p,"description":description}

def overlap(rows,rule):
    wanted=rule["protocol"];port=rule["external_port"]
    for row in rows:
        protocol=str(row.get("protocol","")).upper()
        if protocol not in ("TCP","UDP","TCP/UDP","TCPUDP","BOTH","ALL"):raise NatError("Unknown existing mapping protocol")
        if protocol in ("TCP","UDP") and protocol!=wanted:continue
        start=row.get("external_port")
        if start is None:raise NatError("Unknown existing port range")
        end=row.get("external_end") or start
        if start<=port<=end:return True
    return False

def summarize(rule):
    return f'{rule.get("id","")} {rule.get("protocol","?")} {rule.get("external_port","?")} → {rule.get("internal_client","?")}:{rule.get("internal_port","?")} · {rule.get("description","")}'
