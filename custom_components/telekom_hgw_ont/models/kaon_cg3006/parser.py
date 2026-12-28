"""Whitelist only confirmed public technical fields. Never return credentials."""
from __future__ import annotations
import re
import math
from datetime import datetime

def out_body(raw):
    return raw.get("out-body") if isinstance(raw,dict) else None

def _dict(value):
    return value if isinstance(value,dict) else {}

def _text(v):
    if not isinstance(v,(str,int,float)) or isinstance(v,bool):
        return None
    s=str(v).strip()
    if not s or s.lower() in ("n/a","na","none","--","unknown","-"):
        return None
    return s[:255]

def _number(v):
    if isinstance(v,bool):return None
    if isinstance(v,(int,float)):
        return v if math.isfinite(v) else None
    if not isinstance(v,str):
        return None
    m=re.fullmatch(r"\s*([-+]?\d+(?:[.,]\d+)?)\s*(?:dBmV|dB|degree Celsius|°C|C|Hz|kHz|MHz|GHz|B|bytes?|packets?)?\s*",v,re.I)
    if not m:return None
    n=float(m.group(1).replace(",","."))
    return int(n) if math.isfinite(n) and n.is_integer() else n if math.isfinite(n) else None

def _frequency(v):
    """KAON channel frequency and width reported in Hz; units if provided."""
    n=_number(v)
    if n is None or n<=0:return None
    if isinstance(v,str):
        lower=v.lower().strip()
        if lower.endswith("ghz"):return n*1000
        if lower.endswith("mhz"):return n
        if lower.endswith("khz"):return n/1000
    return n/1_000_000

def _boolean(v):
    if type(v) is bool:return v
    if isinstance(v,(int,str)):
        if str(v).strip().lower() in ("1","true","on","enabled","enable","yes","up","active"):return True
        if str(v).strip().lower() in ("0","false","off","disabled","disable","no","down","inactive"):return False
    return None

def _bool_label(v):
    flag=_boolean(v)
    return "Bekapcsolva" if flag is True else "Kikapcsolva" if flag is False else None

def _duration(v):
    if not isinstance(v,str):return None
    t=v.strip()
    m=re.fullmatch(r"\s*(\d+)D\s*(\d+)H\s*(\d+)M\s*(\d+)S\s*",t,re.I)
    if m:
        d,h,mn,s=map(int,m.groups())
        return d*86400+h*3600+mn*60+s
    m=re.fullmatch(r"(\d+):([0-5]?\d):([0-5]?\d):([0-5]?\d)",t)
    if m:
        d,h,mn,s=map(int,m.groups())
        return d*86400+h*3600+mn*60+s
    return None

def _map(raw, fields):
    source=_dict(out_body(raw))
    result={}
    for key,(target,convert) in fields.items():
        if key in source:
            result[target]=convert(source[key])
    return result

def summarize_channels(ds,us):
    locked_ds=[r for r in ds if r["locked"]]
    locked_us=[r for r in us if r["locked"]]
    d30=[r for r in ds if "ofdm" not in str(r.get("type") or "").lower()]
    d31=[r for r in ds if "ofdm" in str(r.get("type") or "").lower()]
    def get(vals,key,fn):
        candidates=[r[key] for r in vals if r.get(key) is not None]
        return fn(candidates) if candidates else None
    return {"downstream_channels":len(locked_ds),"upstream_channels":len(locked_us),
            "ds30_channels":sum(r["locked"] for r in d30),
            "ds31_channels":sum(r["locked"] for r in d31),
            "ds_power_min":get(locked_ds,"power_dbmv",min),"ds_power_max":get(locked_ds,"power_dbmv",max),
            "snr_min":get(locked_ds,"snr_db",min),"snr_max":get(locked_ds,"snr_db",max),
            "us_power_min":get(locked_us,"power_dbmv",min),"us_power_max":get(locked_us,"power_dbmv",max),
            "ds30_table":d30,"ds31_table":d31,"us_table":us}


def put(out,key,val):
    if val is not None:out[key]=val

def parse_info(raw):
    out={}
    if not isinstance(raw,dict):return out
    for key,target in (("version","docsis_version"),("class","docsis_class"),("hw","hardware_version"),
                       ("sw","cm_software_version"),("mac","cm_mac"),("serial","serial"),("cert","cm_certificate")):
        val=_text(raw.get(key))
        if val and "example" not in val.lower():put(out,target,val)
    return out

def parse_system(raw):
    if not isinstance(raw,dict):return {}
    out={}
    put(out,"uptime",_number(raw.get("uptime")))
    put(out,"sys_time",_number(raw.get("localtime")))
    load=raw.get("load")
    if isinstance(load,list):
        for i,k in enumerate(("load1","load5","load15")):
            if i>=len(load):break
            n=_number(load[i])
            if n is not None and n>=0:out[k]=n/65536
    mem=raw.get("memory")
    if isinstance(mem,dict):
        for key in ("total","free","shared","buffered","available","cached"):
            put(out,"memory_"+key,_number(mem.get(key)))
        total=out.get("memory_total")
        avail=out.get("memory_available")
        if total and avail is not None and 0<=avail<=total:
            out["memory_usage"]=round((total-avail)/total*100,2)
    swap=raw.get("swap")
    if isinstance(swap,dict):
        put(out,"swap_total",_number(swap.get("total")));put(out,"swap_free",_number(swap.get("free")))
    return out

def parse_startup(raw):
    if not isinstance(raw,dict):return {}
    out={}
    for key,target in (("ip","cm_ip"),("ipprov","cm_ip_provision"),("lease","cm_lease"),("leaseend","cm_lease_end"),
                       ("downstream","startup_downstream"),("connection","startup_connectivity"),("boot","startup_boot"),
                       ("cfg","startup_configuration"),("security","startup_security"),("startfreq","startup_frequency")):
        put(out,target,_text(raw.get(key)))
    return out

def parse_interface(raw,prefix):
    if not isinstance(raw,dict):return {}
    out={}
    put(out,prefix+"_status",_bool_label(raw.get("up")))
    put(out,prefix+"_available",_bool_label(raw.get("available")))
    put(out,prefix+"_pending",_bool_label(raw.get("pending")))
    put(out,prefix+"_proto",_text(raw.get("proto")))
    put(out,prefix+"_interface",_text(raw.get("device")))
    put(out,prefix+"_duration",_number(raw.get("uptime")))
    for name,key in (("ipv4-address","ipv4"),("ipv6-address","ipv6"),("ipv6-prefix","ipv6_prefix")):
        rows=raw.get(name)
        if isinstance(rows,list):
            for row in rows:
                if isinstance(row,dict):
                    a=_text(row.get("address"))
                    if a and a not in ("0.0.0.0","::"):
                        out[prefix+"_"+key]=a
                        if key=="ipv4":put(out,prefix+"_netmask",_number(row.get("mask")))
                        break
    route=raw.get("route")
    if isinstance(route,list):
        for row in route:
            if isinstance(row,dict) and row.get("target")=="0.0.0.0":
                put(out,prefix+"_gateway",_text(row.get("nexthop")));break
    dns=raw.get("dns-server")
    if prefix=="wan" and isinstance(dns,list):
        for i,item in enumerate(dns[:3],1):put(out,"dns"+str(i),_text(item))
    return out

def parse_network(raw):
    out={}
    if not isinstance(raw,dict):return out
    rows=raw.get("interface")
    if not isinstance(rows,list):return out
    for row in rows:
        if isinstance(row,dict) and row.get("interface") in ("wan","lan"):
            out.update(parse_interface(row,row["interface"]))
    return out

def parse_wifi(ifaces,radios):
    out={}
    values=ifaces.get("values") if isinstance(ifaces,dict) else None
    if isinstance(values,dict):
        for i,p in enumerate(("wifi_24","wifi_5")):
            row=values.get("default_radio"+str(i))
            if isinstance(row,dict) and row.get("device")=="radio"+str(i) and row.get("ifname")=="wl"+str(i):
                put(out,p+"_ssid",_text(row.get("ssid")))
                flag=_boolean(row.get("disabled"))
                if flag is not None:
                    out[p+"_primary_enabled"]=not flag
                    out[p+"_status"]=_bool_label(not flag)
                put(out,p+"_security",_text(row.get("encryption")))
                put(out,p+"_security_value",_text(row.get("encryption")))
                put(out,p+"_hidden",_bool_label(row.get("hidden")))
                for source,target in (("interfaceup","interface_up"),("isolate","isolation"),("wmm","wmm"),("wps_pushbutton","wps")):put(out,p+"_"+target,_bool_label(row.get(source)))
                for source,target in (("mode","mode"),("network","network")):put(out,p+"_"+target,_text(row.get(source)))
            radio=radios[i] if isinstance(radios,list) and i<len(radios) else None
            if isinstance(radio,dict):
                r=radio.get("values")
                if isinstance(r,dict):
                    radio_disabled=_boolean(r.get("disabled"))
                    if radio_disabled is not None:
                        out[p+"_radio_enabled"]=not radio_disabled;out[p+"_radio_status"]=_bool_label(not radio_disabled)
                    if i==0:
                        bs=_boolean(r.get("bandsteering"));put(out,"wifi_24_steering_enabled",bs);put(out,"wifi_24_steering",_bool_label(bs))
                    put(out,p+"_channel",_number(r.get("channel")))
                    put(out,p+"_bandwidth",_text(r.get("htmode")))
                    put(out,p+"_tx_power",_number(r.get("txpower")))
                    put(out,p+"_nmode",_text(r.get("hwmode")))
                    put(out,p+"_country",_text(r.get("country")))
                    put(out,p+"_band",_text(r.get("band")))
            for j in range(1,5):
                g=values.get("radio"+str(i)+"_"+str(j));gp=p+"_guest"+str(j)
                if isinstance(g,dict) and g.get("device")=="radio"+str(i):
                    put(out,gp+"_ssid",_text(g.get("ssid")));put(out,gp+"_security",_text(g.get("encryption")))
                    for k in ("hidden","interfaceup","isolate","disabled"):put(out,gp+"_"+k,_bool_label(g.get(k)))
    return out

def parse_channels(raw,upstream=False):
    if not isinstance(raw,dict) or not isinstance(raw.get("channels_data"),list):return None
    rows=[]
    for row in raw["channels_data"][:256]:
        if not isinstance(row,list) or len(row)<9:continue
        idx=_number(row[0]);cid=_number(row[1])
        if idx is None or cid is None:continue
        f=_frequency(row[5])
        locked=str(row[4]).lower()=="locked" and f is not None
        rows.append({"index":idx,"id":cid,"type":_text(row[2]),"bonding":_text(row[3]),
                     "lock_status":_text(row[4]),"locked":locked,
                     "frequency_mhz":f if locked else None,
                     "width_mhz":_frequency(row[6]) if locked else None,
                     "snr_db":_number(row[7]) if locked and not upstream else None,
                     "power_dbmv":_number(row[7] if upstream else row[8]) if locked else None,
                     "modulation":_text(row[8] if upstream else row[9]) if locked and (upstream or len(row)>9) else None,
                     "unerrored":_number(row[10]) if locked and not upstream and len(row)>12 else None,
                     "corrected":_number(row[11]) if locked and not upstream and len(row)>12 else None,
                     "uncorrectable":_number(row[12]) if locked and not upstream and len(row)>12 else None})
    return rows

def parse_modem_status(raw):
    if not isinstance(raw,dict):return {}
    out={}
    m=re.fullmatch(r"(\d+)d\s+(\d+)h:(\d+)m:(\d+)s",str(raw.get("uptime","")))
    if m:
        d,h,mn,s=map(int,m.groups());out["cm_uptime"]=d*86400+h*3600+mn*60+s
    put(out,"network_access",_text(raw.get("access")))
    put(out,"cm_ip",_text(raw.get("ip")))
    put(out,"cm_ipv6",_text(raw.get("ipv6")))
    m=re.fullmatch(r"([-+]?\d+(?:\.\d+)?)\s+degrees? of Celsius",str(raw.get("temp","")),re.I)
    if m:put(out,"temperature",_number(m.group(1)))
    return out

def parse_board(raw):
    if not isinstance(raw,dict):return {}
    out={}
    for key,target in (("model","board_model"),("board_name","board_name"),("kernel","kernel"),("hostname","hostname")):
        put(out,target,_text(raw.get(key)))
    release=raw.get("release")
    if isinstance(release,dict):
        for key,target in (("distribution","distribution"),("version","firmware"),("revision","revision"),("target","firmware_target"),("description","firmware_description")):
            put(out,target,_text(release.get(key)))
    return out

def parse_devices(raw):
    if not isinstance(raw,dict):return []
    out=[]
    for name,row in raw.items():
        if not isinstance(name,str) or not re.fullmatch(r"(?:br[02]|eth[1-9]|cm0|wl[01](?:[.][0-9])?)",name) or not isinstance(row,dict):continue
        item={"name":name}
        for key in ("up","carrier","type","duplex","speed","mtu"):
            put(item,key,_bool_label(row.get(key)) if key in ("up","carrier") else _text(row.get(key)))
        stats=row.get("statistics") or row.get("stats")
        if isinstance(stats,dict):
            for key in ("rx_bytes","tx_bytes","rx_packets","tx_packets","rx_errors","tx_errors","rx_drops","tx_drops"):
                val=_number(stats.get(key,stats.get(key[:-1]+"ped") if key.endswith("drops") else None))
                if val is not None and val>=0:put(item,key,val)
        out.append(item)
    return out
