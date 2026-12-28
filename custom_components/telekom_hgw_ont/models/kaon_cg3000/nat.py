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
        if not isinstance(id,str) or not re.fullmatch(r"[1-9][0-9]{0,5}",id) or not isinstance(row,dict):return None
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

def _out(raw):
    return raw.get("out-body") if isinstance(raw,dict) and isinstance(raw.get("out-body"),dict) else None

def lan_subnet(raw):
    r=_out(raw)
    if r is None:return None
    try:
        lan=ipaddress.IPv4Address(r.get("ipaddr"))
        net=ipaddress.IPv4Network((str(lan),r.get("netaddr")),strict=False)
        if lan in (net.network_address,net.broadcast_address) or not any(lan in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):return None
        return str(lan),str(net.netmask)
    except (ValueError,TypeError):return None

def parse_kaon_rules(raw):
    data=_out(raw)
    if data is None or not isinstance(data.get("list"),list) or len(data["list"])>256:return None
    result=[];seen=set()
    for r in data["list"]:
        if not isinstance(r,dict):return None
        try:
            address=str(ipaddress.IPv4Address(r.get("serverip")))
        except (ValueError,TypeError):return None
        ext=_int(r.get("startport"));end=_int(r.get("endtport"));intr=_int(r.get("intportstart"));iend=_int(r.get("intportend"))
        if any(v is None or not 1<=v<=65535 for v in (ext,end,intr,iend)) or end<ext or iend<intr:return None
        proto=r.get("proto");name=r.get("name");ifname=r.get("ifname");enabled=_bool(r.get("use"))
        if proto not in ("TCP","UDP") or not isinstance(name,str) or not isinstance(ifname,str) or enabled is None or len(name)>120 or any(ord(c)<32 or ord(c)==127 for c in name):return None
        composite=f"{address}|{ext}|{end}|{proto}|{intr}|{iend}|,"
        if composite in seen:return None
        seen.add(composite)
        # Native selector encodes the six exact tuple fields. Do not delete unknown interfaces.
        result.append({"id":composite,"description":name,"external_port":ext,"external_end":end,"internal_port":intr,"internal_end":iend,
            "internal_client":address,"protocol":proto,"interface":ifname,"remote_host":str(r.get("srcip") or ""),"enabled":enabled,
            "origin":"Static" if ifname=="wanbridge" and r.get("srcip")=="" else "Other"})
    return result

def parse_kaon_dmz(raw):
    d=_out(raw)
    if d is None or not isinstance(d.get("ipaddr"),str) or _bool(d.get("use")) is not True:return None
    ip=d["ipaddr"]
    if ip:
        try:ip=str(ipaddress.IPv4Address(ip))
        except ValueError:return None
    return {"enabled":bool(ip),"destination":ip}

def kaon_add_payload(rule):
    body={"group0":"custom-service","select-port-forwarding-list":"select-one","custom-service":rule["description"],"proto":"0",
          "ip-address":rule["internal_client"],"name":rule["description"]}
    for index in range(12):
        vals=(str(rule["external_port"]),str(rule["external_port"]),rule["protocol"],str(rule["internal_port"]),str(rule["internal_port"])) if index==0 else ("","","TCP","","")
        for cell,v in enumerate(vals):body[f"row{index}cell{cell}"]=v
    return {"in-body":body}

def valid_kaon_payload(method,path,payload):
    if not isinstance(payload,dict) or set(payload)!={"in-body"} or not isinstance(payload["in-body"],dict):return False
    b=payload["in-body"]
    if path=="/api/access-control/dmz-host" and method=="PUT":
        if set(b)!={"dmz-host","ip-address"} or b["dmz-host"] is not True or not isinstance(b["ip-address"],str):return False
        if not b["ip-address"]:return True
        try:return any(ipaddress.IPv4Address(b["ip-address"]) in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
        except ValueError:return False
    if path!="/api/access-control/nat/port-forwarding":return False
    if method=="DELETE":
        if set(b)!={"name"} or not isinstance(b["name"],str):return False
        m=re.fullmatch(r"(\d+\.\d+\.\d+\.\d+)\|([1-9]\d{0,4})\|([1-9]\d{0,4})\|(TCP|UDP)\|([1-9]\d{0,4})\|([1-9]\d{0,4})\|,",b["name"])
        if not m:return False
        try:
            ipaddress.IPv4Address(m[1]);ports=[int(m[i]) for i in (2,3,5,6)]
            return all(1<=n<=65535 for n in ports) and ports[0]<=ports[1] and ports[2]<=ports[3]
        except ValueError:return False
    if method!="PUT":return False
    try:
        name=b["name"];ip=b["ip-address"];ext=_int(b["row0cell0"]);intr=_int(b["row0cell3"]);proto=b["row0cell2"]
        if not isinstance(name,str) or not 1<=len(name)<=64 or any(ord(c)<32 or ord(c)==127 for c in name) or ext is None or intr is None or not 1<=ext<=65535 or not 1<=intr<=65535 or proto not in ("TCP","UDP"):return False
        if not any(ipaddress.IPv4Address(ip) in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):return False
        return payload==kaon_add_payload({"description":name,"internal_client":ip,"external_port":ext,"internal_port":intr,"protocol":proto})
    except (ValueError,TypeError,KeyError):return False
