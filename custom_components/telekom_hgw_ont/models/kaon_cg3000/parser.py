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

def parse_cm(raw):
    data=_map(raw,{
        "specification":("docsis_version",_text),"hardware-version":("hardware_version",_text),
        "software-version":("cm_software_version",_text),"cm-sn":("serial",_text),
        "cm-hwaddr":("cm_mac",_text),"cm-cert":("cm_certificate",_text),
        "uptime":("cm_uptime",_duration),"network-access":("network_access",_text),
        "cm-ipaddr":("cm_ip",_text),"board-temperature":("temperature",_number),
    })
    if not str(data.get("hardware_version") or "").upper().startswith("CG3000"):
        raise ValueError("Not a verified KAON CG3000")
    data["model"]="CG3000"
    return data

def parse_system(raw):
    return _map(raw,{
        "build-timestamp":("build_timestamp",_text),"software-version":("firmware",_text),
        "uptime":("uptime",_duration),"systime":("sys_time",_text),"datetime":("date_time",_text),
        "wan-hwaddr":("wan_mac",_text),"cm-hwaddr":("cm_mac",_text),"lan-hwaddr":("lan_mac",_text),
    })

def parse_wan(raw):
    return _map(raw,{
        "firewall":("firewall",_text),"desc":("wan_description",_text),"ifname":("wan_interface",_text),
        "status":("wan_status",_text),"use-nat":("nat_status",_bool_label),
        "use-ipv6":("ipv6_status",_bool_label),"use-mld_proxy":("mld_proxy",_bool_label),
        "use-igmp_proxy":("igmp_proxy",_bool_label),"ipv4_address":("wan_ipv4",_text),
        "netaddr":("wan_netmask",_text),"gwaddr":("wan_gateway",_text),"ipv6_address":("wan_ipv6",_text),
        "dns1":("dns1",_text),"dns2":("dns2",_text),"dns3":("dns3",_text),
        "ipv6_prefix":("wan_ipv6_prefix",_text),"duration":("wan_duration",lambda v:_duration(v) if _duration(v) is not None else _text(v)),
        "expires":("wan_expires",_text),
    })

def parse_lan(raw):
    return _map(raw,{"interface":("lan_interface",_text),"ipv4_address":("lan_ipv4",_text),
                     "ipv6_address":("lan_ipv6",_text),"ipv6_prefix":("lan_ipv6_prefix",_text)})

def parse_internet(raw):
    data=_dict(_dict(raw).get("internet"))
    return {"internet_status":_text(data["status"])} if "status" in data else {}

def parse_startup(raw):
    source=_dict(out_body(raw))
    data={}
    for key in ("adc","boot","connectivity","configuration","security"):
        v=_dict(source.get(key))
        if key+"-status" in source:
            data["startup_"+key]=_text(source[key+"-status"])
        elif "status" in v:
            data["startup_"+key]=_text(v["status"])
        if key+"-comment" in source:
            data["startup_"+key+"_comment"]=_text(source[key+"-comment"])
        elif "comment" in v:
            data["startup_"+key+"_comment"]=_text(v["comment"])
    return data

def parse_channels(raw,upstream=False):
    source=_dict(out_body(raw))
    table=source.get("table")
    if not isinstance(table,list):
        return []
    rows=[]
    for row in table[:256]:
        if not isinstance(row,dict):continue
        idx=_number(row.get("index"))
        cid=_number(row.get("id"))
        if idx is None and cid is None:continue
        lock=row.get("lock-status")
        # A channel is only a measured channel if the firmware reports lock
        # and a positive frequency. No fake 0 Hz/-51.3 dBmV reading.
        locked=_boolean(lock)
        if isinstance(lock,str) and lock.strip().lower() in ("locked","lock"):locked=True
        if isinstance(lock,str) and lock.strip().lower() in ("unlocked","not locked","notlocked"):locked=False
        freq=_frequency(row.get("frequency")) if locked is True else None
        measured=locked is True and freq is not None
        rows.append({
            "index":idx,"id":cid,"locked":bool(measured),
            "lock_status":_text(lock) if type(lock) is not bool else ("Locked" if lock else "Unlocked"),
            "type":_text(row.get("channel-type")),
            "bonding":_text(row.get("bonding-status")),
            "frequency_mhz":freq if measured else None,
            "width_mhz":_frequency(row.get("width")) if measured else None,
            "snr_db":_number(row.get("snr")) if measured and not upstream else None,
            "power_dbmv":_number(row.get("level" if upstream else "receive-level")) if measured else None,
            "modulation_profile":_text(row.get("mod-pro-id")) if upstream else None,
        })
    return rows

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

_WLAN={"ssid":("ssid",_text),"bssid":("bssid",_text),"status":("status",_bool_label),
       "hidden":("hidden",_bool_label),"isolate":("isolation",_bool_label),
       "max-clients":("max_clients",_number),"osen":("osen",_bool_label),
       "preauth":("preauth",_bool_label),"reauth":("reauth",_number),"rekey":("rekey",_number),
       "r-server-ip":("radius_server_ip",_text),"r-server-port":("radius_server_port",_number),
       "r-key-len":("radius_key_length",_number),"pmf":("pmf",_text),
       "enc-method":("security",_text),"enc-key-len":("key_length",_number),"enc-algorithm":("encryption",_text)}
_RADIO={"id":("id",_number),"wmf":("wmf",_bool_label),"bandwidth":("bandwidth",_text),"wmm":("wmm",_bool_label),
        "txpwr":("tx_power",_text),"sideband":("sideband",_text),"airtime-frame":("airtime",_bool_label),
        "channel":("channel",_number),"bwcap":("bwcap",_text),"phy":("phy",_text),"currbw":("current_bandwidth",_text),
        "nmode":("nmode",_text),"dfs":("dfs",_bool_label),"wmm-adv":("wmm_advanced",_bool_label),"obss":("obss",_bool_label)}

def _named(source,mapping,prefix,output):
    for k,(target,convert) in mapping.items():
        if k in source:
            output[prefix+"_"+target]=convert(source[k])

def parse_wifi(raw):
    if not isinstance(raw,dict):return {}
    result={}
    if "band-steering" in raw:
        result["wifi_24_steering"]=_bool_label(raw.get("band-steering"))
        result["wifi_24_steering_enabled"]=_boolean(raw.get("band-steering"))
    for name,prefix,guest in (("2g","wifi_24","guest_24"),("5g","wifi_5","guest_5")):
        band=_dict(raw.get(name))
        _named(_dict(band.get("radio")),_RADIO,prefix,result)
        wlans=band.get("wlans")
        if not isinstance(wlans,list):continue
        for wlan in wlans:
            if not isinstance(wlan,dict):continue
            wssid=wlan.get("ssid_id")
            if str(wssid)=="0":
                pre=prefix
            elif str(wssid)=="1":
                pre=guest
            else:
                continue
            _named(wlan,_WLAN,pre,result)
            if pre==prefix and "status" in wlan:
                result[prefix+"_radio_enabled"]=_boolean(wlan["status"])
            if pre==prefix:
                result[prefix+"_security_value"]=_text(wlan.get("enc-method"))
    return result

def parse_wps(raw):
    return _map(raw,{"24g-wps-enable":("wifi_24_wps",_bool_label),"5g-wps-enable":("wifi_5_wps",_bool_label)})

def parse_interfaces(raw):
    source=out_body(raw)
    if not isinstance(source,list):return []
    result=[]
    for row in source[:32]:
        if not isinstance(row,dict):continue
        name=row.get("name")
        # Allow technical interface labels only, not client identifiers.
        if not isinstance(name,str) or not re.fullmatch(r"[a-zA-Z0-9._ -]{1,48}",name):continue
        item={"name":name}
        for source_name,prefix in (("received","rx"),("transmitted","tx")):
            counters=_dict(row.get(source_name))
            for key in ("bytes","packets","errors","drops"):
                if key in counters:
                    v=_number(counters[key])
                    item[prefix+"_"+key]=int(v) if v is not None and v>=0 and int(v)==v else None
        result.append(item)
    return result

def parse_security_log(raw):
    source=out_body(raw)
    if not isinstance(source,list):return {}
    data={"security_log_count":len(source)}
    rows=[row for row in source if isinstance(row,dict)]
    if not rows:return data
    # A log may include account names/IPs/passwords. Return only timestamp,
    # and a broad type, never raw log messages or account details.
    recent=rows[0]
    data["security_last_time"]=_text(recent.get("date-time"))
    msg=str(recent.get("message","")).lower()
    data["security_last_type"]=("Hitelesítés" if any(word in msg for word in ("login","password","auth")) else
                                "Rendszer" if any(word in msg for word in ("reset","reboot","system")) else
                                "Hálózat" if any(word in msg for word in ("dhcp","connection","network")) else "Esemény")
    return data
