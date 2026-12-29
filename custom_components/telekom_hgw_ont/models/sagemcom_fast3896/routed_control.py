"""Authenticated, exact-path Fast3896 router profile controls.

No credentials enter snapshots; operations are explicit, identity bound and never
retried after submission. Transport and session serialization remain in api.py.
"""
from __future__ import annotations
import re,ipaddress,asyncio
from hmac import compare_digest
from nat_control import NatError,parse_xmo,valid_rule,valid_dmz,overlap
from nat_data import PORT_MAPPINGS as NAT, BRIDGE_PROFILE, DMZ, combined_mode
from network_data import NETWORK_PATHS
from api import SagemcomError

INFO="Device/DeviceInfo/"
MODE=INFO+"Mode"
LEGACY=NETWORK_PATHS["bridge_mode"]
MAC=NETWORK_PATHS["cm_mac"]
MAC_FALLBACK='Device/Docsis/Interfaces/Interface[Alias="CM"]/MACAddress'
LAN='Device/IP/Interfaces/Interface[Alias="IP_BR_LAN"]/IPv4Addresses'
SSIDS=('Device/WiFi/SSIDs/SSID[Alias="WL_GUEST"]/','Device/WiFi/SSIDs/SSID[Alias="WL_GUEST_5G"]/')
APS=('Device/WiFi/AccessPoints/AccessPoint[Alias="GUEST1"]/','Device/WiFi/AccessPoints/AccessPoint[Alias="GUEST3"]/')

def bool_value(v):
    if v is True or v in (1,"1","true","True"):return True
    if v is False or v in (0,"0","false","False"):return False
    return None

def mac_value(v):
    if not isinstance(v,str):return None
    s=v.replace(":","").replace("-","").lower()
    return s if re.fullmatch(r"[a-f0-9]{12}",s) and s not in ("0"*12,"f"*12) else None

def valid_ssid(v):
    return isinstance(v,str) and bool(v.strip()) and len(v.encode("utf-8"))<=32 and all(32<=ord(c)!=127 for c in v)
def valid_key(v):
    return isinstance(v,str) and 8<=len(v)<=63 and all(32<=ord(c)<=126 for c in v) and bool(v.strip()) and not re.fullmatch(r"[*xX]+",v)

async def read(client,paths):
    # Require exact matching action IDs, positive per-action ack, no duplicate rows.
    acts=await client._post([{"id":i,"method":"getValue","xpath":p,"options":{}} for i,p in enumerate(paths)])
    out={}
    for row in acts:
        if not isinstance(row,dict) or row.get("error",{}).get("description")!="XMO_NO_ERR":continue
        try:
            index=int(row["id"])
            if index<0 or index>=len(paths) or paths[index] in out:raise ValueError()
            value=row["callbacks"][0]["parameters"]["value"]
        except (ValueError,TypeError,KeyError,IndexError):raise SagemcomError("Unverified control read") from None
        if value is not None:out[paths[index]]=value
    return out

async def optional(client,path):
    try:return (await read(client,[path])).get(path)
    except SagemcomError:return None

async def identity(client):
    fields=await read(client,[INFO+"ModelName",INFO+"ModelNumber",INFO+"SerialNumber",MODE,BRIDGE_PROFILE])
    serial=fields.get(INFO+"SerialNumber")
    if fields.get(INFO+"ModelName")!="FAST3896_MAGYAR" or fields.get(INFO+"ModelNumber")!="FAST3896" or fields.get(MODE)!="GW" or fields.get(BRIDGE_PROFILE)!="routed" or not isinstance(serial,str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,80}",serial):
        raise SagemcomError("Verified routed FAST3896 identity required")
    legacy=await optional(client,LEGACY)
    if combined_mode(legacy,fields.get(BRIDGE_PROFILE))!="router":
        raise SagemcomError("Verified routed mode required")
    mac=mac_value(await optional(client,MAC_FALLBACK))
    if not mac:raise SagemcomError("Verified cable modem MAC required")
    return {"serial":serial.lower(),"cm_mac":mac}

def lan_subnet(raw):
    if not isinstance(raw,list):return None
    rows=[r for r in raw if isinstance(r,dict) and r.get("Alias")=="IP_BR_LAN_ADDRESS" and r.get("Status")=="ENABLED"]
    if len(rows)!=1:return None
    try:
        addr=ipaddress.IPv4Address(rows[0]["IPAddress"])
        net=ipaddress.IPv4Network((str(addr),rows[0]["SubnetMask"]),strict=False)
        valid=any(addr in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
        if not valid or addr in (net.network_address,net.broadcast_address):return None
        return str(addr),str(net.netmask)
    except (ValueError,TypeError,KeyError):return None

async def get_nat(client):
    result=parse_xmo(await optional(client,NAT))
    if result is None:raise SagemcomError("Unverified NAT table")
    return result

async def guest_snapshot(client,band):
    if type(band) is not int or band not in (0,1):return None
    s=SSIDS[band];a=APS[band]
    paths=[s+p for p in ("SSID","Enable","Status","LowerLayers")]+[a+p for p in ("Enable","Status","SSIDReference","IsolationEnable","Security/ModeEnabled")]
    raw=await read(client,paths)
    ap=bool_value(raw.get(a+"Enable"));enabled=bool_value(raw.get(s+"Enable"));isolation=bool_value(raw.get(a+"IsolationEnable"))
    name=raw.get(s+"SSID");mode=raw.get(a+"Security/ModeEnabled")
    refs=(raw.get(s+"LowerLayers")=="Device/WiFi/Radios/Radio["+("RADIO2G4" if band==0 else "RADIO5G")+"]"
          and raw.get(a+"SSIDReference")=="Device/WiFi/SSIDs/SSID["+("WL_GUEST" if band==0 else "WL_GUEST_5G")+"]")
    if not refs:return None
    out={"ssid":name if valid_ssid(name) else None,"enabled":enabled,"isolation":isolation,"mode":mode if isinstance(mode,str) else None,
         "ap_status":raw.get(a+"Status") if isinstance(raw.get(a+"Status"),str) else None,
         "ssid_status":raw.get(s+"Status") if isinstance(raw.get(s+"Status"),str) else None,
         "writable":ap is True and enabled is not None and isolation is True and valid_ssid(name) and mode=="WPA2_WPA3_PERSONAL"}
    return out

async def guest_change(client,action,data):
    if type(data.get("band")) is not int or data["band"] not in (0,1):return "unavailable"
    band=data["band"];s=SSIDS[band];a=APS[band]
    before=await guest_snapshot(client,band)
    if not before or before.get("writable") is not True:return "unavailable"
    if action=="guest_ssid":
        value=data.get("value")
        if not valid_ssid(value):return "unavailable"
        if value==before["ssid"]:return "unchanged"
        try:
            await set_action(client,"setValue",s+"SSID",{"value":value})
            after=await guest_snapshot(client,band)
            if not after or not after.get("writable") or after.get("ssid")!=value or after.get("enabled")!=before.get("enabled"):return "uncertain"
            return "applied"
        except Exception:return "uncertain"
    if action=="guest_enable":
        value=data.get("value")
        if type(value) is not bool:return "unavailable"
        if value==before["enabled"]:return "unchanged"
        # Verified firmware off state is AP=true, SSID=false, not AP=false.
        try:
            acts=await client._post([{"id":0,"method":"setValue","xpath":a+"Enable","parameters":{"value":True}},
                {"id":1,"method":"setValue","xpath":s+"Enable","parameters":{"value":value}}])
            if len(acts)!=2 or {str(x.get("id")) for x in acts}!={"0","1"} or any(x.get("error",{}).get("description")!="XMO_NO_ERR" for x in acts):return "uncertain"
            after=await guest_snapshot(client,band)
            if not after or not after.get("writable") or after.get("enabled") is not value or after.get("ssid")!=before.get("ssid"):return "uncertain"
            return "applied"
        except Exception:return "uncertain"
    return "unavailable"

async def read_snapshot(client):
    result=await identity(client)
    lan=lan_subnet(await optional(client,LAN))
    if lan:
        result["lan_ipv4"],result["lan_mask"]=lan
        try:
            rules,dmz=await get_nat(client)
            result.update(port_forward_rules=rules,port_forward_available=True,port_forward_writable=True)
            if dmz:
                result.update(dmz_enabled=dmz["enabled"],dmz_destination=dmz["destination"] or "—",dmz_writable=True)
        except SagemcomError:pass
    for i in range(2):
        try:
            guest=await guest_snapshot(client,i)
            if guest is not None:result["guest_"+str(i)]=guest
        except SagemcomError:pass
    return result

async def set_action(client,method,path,parameters=None):
    action={"id":0,"method":method,"xpath":path}
    if parameters is not None:action["parameters"]=parameters
    rows=await client._post([action])
    if len(rows)!=1 or rows[0].get("error",{}).get("description")!="XMO_NO_ERR":raise SagemcomError("No verified mutation acknowledgement")

def uid_path(uid):
    if not isinstance(uid,str) or not re.fullmatch(r"[1-9][0-9]{0,5}",uid) or uid=="1":raise SagemcomError("Unverified user rule UID")
    return NAT+'/PortMapping[@uid='+uid+']'

async def nat_change(client,action,rule,lan,before,dmz):
    old={r["id"]:r for r in before}
    if action=="nat_add":
        try:
            wanted=valid_rule(rule,*lan)
            if overlap(before,wanted):raise NatError("Conflicting forwarding rule")
        except NatError:return "unavailable"
        aliases={r.get("alias") for r in before}
        alias=next(("PORTFW_RULE_"+str(i) for i in range(1,257) if "PORTFW_RULE_"+str(i) not in aliases),None)
        if alias is None:return "unavailable"
        params={"Enable":False,"Service":"NONE","Protocol":wanted["protocol"],"Description":wanted["description"],"RemoteHost":"","InternalClient":wanted["internal_client"],
                "ExternalPortEndRange":wanted["external_port"],"InternalPort":wanted["internal_port"],"ExternalPort":wanted["external_port"],"Alias":alias}
        try:
            await set_action(client,"addChild",NAT,{"value":{"PortMapping":params}})
            after,after_dmz=await get_nat(client)
            new={r["id"]:r for r in after};extra=set(new)-set(old)
            if len(extra)!=1 or any(new.get(k)!=v for k,v in old.items()) or dmz!=after_dmz:return "uncertain"
            uid=next(iter(extra));created=new[uid]
            if created.get("origin")!="Static" or created.get("alias")!=alias or created.get("enabled") is not False or any(created.get(k)!=v for k,v in wanted.items()) or created.get("external_end")!=wanted["external_port"]:return "uncertain"
            await set_action(client,"setValue",uid_path(uid)+"/Enable",{"value":True})
            final,final_dmz=await get_nat(client)
            if {r["id"]:r for r in final}!={**new,uid:{**created,"enabled":True}} or final_dmz!=dmz:return "uncertain"
            return "applied"
        except Exception:return "uncertain"
    if action=="nat_edit":
        current_rule=rule.get("rule");name=rule.get("description");enabled=rule.get("enabled")
        if not isinstance(current_rule,dict) or not isinstance(name,str) or not 1<=len(name)<=64 or any(ord(c)<32 or ord(c)==127 for c in name) or type(enabled) is not bool:return "unavailable"
        uid=current_rule.get("id");current=old.get(uid)
        if current is None or current_rule!=current or current.get("origin")!="Static":return "unavailable"
        if current.get("description")==name and current.get("enabled") is enabled:return "unchanged"
        try:
            path=uid_path(uid)
            # Enable last, only after the user-approved name is verified.
            writes=[]
            if current.get("enabled") is True and enabled is False:writes.append(("Enable",False,"enabled"))
            if current.get("description")!=name:writes.append(("Description",name,"description"))
            if current.get("enabled") is False and enabled is True:writes.append(("Enable",True,"enabled"))
            for prop,value,attribute in writes:
                await set_action(client,"setValue",path+"/"+prop,{"value":value})
                old[uid]={**old[uid],attribute:value}
                after,after_dmz=await get_nat(client)
                if {r["id"]:r for r in after}!=old or after_dmz!=dmz:return "uncertain"
            return "applied"
        except Exception:return "uncertain"
    if action=="nat_delete":
        uid=rule.get("id");current=old.get(uid)
        if current is None or rule!=current or current.get("origin")!="Static":return "unavailable"
        try:
            await set_action(client,"deleteChild",uid_path(uid))
            final,final_dmz=await get_nat(client)
            return "applied" if {r["id"]:r for r in final}=={k:v for k,v in old.items() if k!=uid} and final_dmz==dmz else "uncertain"
        except Exception:return "uncertain"
    return "unavailable"

async def dmz_change(client,data,lan,before,dmz):
    if dmz is None:return "unavailable"
    try:wanted=valid_dmz(data,*lan)
    except NatError:return "unavailable"
    if dmz["enabled"]==wanted["enabled"] and dmz["destination"]==wanted["destination"]:return "unchanged"
    try:
        if dmz["enabled"]:
            await set_action(client,"setValue",DMZ+"/Enable",{"value":False})
            back,check=await get_nat(client)
            if back!=before or check!={**dmz,"enabled":False}:return "uncertain"
            dmz=check
        if dmz["destination"]!=wanted["destination"]:
            await set_action(client,"setValue",DMZ+"/InternalClient",{"value":wanted["destination"]})
            back,check=await get_nat(client)
            if back!=before or check!={**dmz,"destination":wanted["destination"]}:return "uncertain"
            dmz=check
        if wanted["enabled"]:
            await set_action(client,"setValue",DMZ+"/Enable",{"value":True})
            back,check=await get_nat(client)
            if back!=before or check!={**dmz,"enabled":True}:return "uncertain"
        return "applied"
    except Exception:return "uncertain"

async def execute(client,payload):
    if not isinstance(payload,dict) or payload.get("confirmed") is not True:return "unavailable"
    expected=payload.get("serial");mac=mac_value(payload.get("cm_mac"))
    actual=await identity(client)
    if not isinstance(expected,str) or not mac or not compare_digest(actual["serial"],expected.lower()) or not compare_digest(actual["cm_mac"],mac):return "unavailable"
    action=payload.get("action");data=payload.get("data")
    if not isinstance(data,dict):return "unavailable"
    if action in ("guest_ssid","guest_enable"):return await guest_change(client,action,data)
    if action in ("nat_add","nat_delete","nat_edit","dmz"):
        lan=lan_subnet(await optional(client,LAN))
        if not lan:return "unavailable"
        before,dmz=await get_nat(client)
        if action=="dmz":return await dmz_change(client,data,lan,before,dmz)
        return await nat_change(client,action,data,lan,before,dmz)
    return "unavailable"
