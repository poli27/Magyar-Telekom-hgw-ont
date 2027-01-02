"""HA diagnostics and standalone support export, explicit safe schema only."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
import re

from .registry import entry_model
from .dashboard_data import channel_rows, freshness, DOCSIS_MODELS
from .support_log import VERSION, history

# Never export raw data, arbitrary strings or config entry data. Strings are
# accepted only from known domain-specific firmware/status formats.
_FIRMWARE = {
    "sagemcom_fast3896": r"FAST3896_MAGYAR_sw[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+[a-z]?-?[0-9]{0,3}",
    "sagemcom_fast5670": r"SGFm[0-9]{4,10}",
    "sagemcom_fast5655v2": r"SG3G[0-9]{4,12}",
    "technicolor_fga2233": r"[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,6}(?:-[0-9]{1,14}){0,3}",
    "vantiva_fga2235": r"[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,6}(?:-[0-9]{1,14}){0,3}",
    "kaon_cg3000": r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}",
    "kaon_cg3006": r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}",
    "kaon_pg2380g": r"MT-MD[0-9]{1,2}-t[0-9]{1,3}",
    "kaon_pg2390g": r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}",
}
# No generic raw strings. Both native and normalized status values listed.
_STATUS_FIELDS = {"pon_status","gpon_state","optical_type","docsis_status","bridge_status","cable_link"}
_STATUSES = frozenset({"NoSignal","DORMANT","UP","DOWN","LowerLayerDown","LOWERLAYERDOWN","INITIAL","OPERATIONAL",
                      "Up","Down","Connected","Disconnected","Not connected","Enabled","Disabled","DIPLEXER",
                      "online","offline","Connected","Not Locked","Active","Denied","Not allowed",
                      "Bekapcsolva","Kikapcsolva","Kapcsolódva","Nincs kapcsolat","ROUTED","BRIDGED","GW",
                      "O1","O2","O3","O4","O5","O6","O7","enabled","disabled","on","off"})
_NUMERIC = frozenset({"uptime","rx_power","tx_power","bias_current","voltage","temperature","cpu_usage","memory_usage",
                      "memory_used","ds_locked","us_locked","snr_min","ds_power_min","ds_power_max","us_power_min","us_power_max",
                      "corrected","uncorrectable","download_total","upload_total","ds30_count","ds31_count","us_count",
                      "reboot_count","wan_rx_bytes","wan_tx_bytes"})
_BOOL = frozenset({"wifi_24_radio_enabled","wifi_5_radio_enabled","wifi_6_radio_enabled","wifi_24_steering_enabled"})
_DATE = frozenset({"last_success","last_successful_poll"})

def _version(value,pattern):
    return value if isinstance(value,str) and len(value)<=64 and re.fullmatch(pattern,value) else None

def _date(value):
    if isinstance(value,str):
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})",value):return None
        try:value=datetime.fromisoformat(value)
        except ValueError:return None
    return value.isoformat(timespec="seconds") if isinstance(value,datetime) and value.tzinfo is not None else None

def safe_technical_values(model,values):
    if not isinstance(values,dict):return {}
    out={}
    for key in _NUMERIC:
        value=values.get(key)
        if type(value) in (int,float) and abs(value)<2**64 and isfinite(value):out[key]=value
    for key in _BOOL:
        value=values.get(key)
        if type(value) is bool:out[key]=value
    for key in _STATUS_FIELDS:
        value=values.get(key)
        if type(value) is bool or isinstance(value,str) and value in _STATUSES:out[key]=value
    for key in _DATE:
        value=_date(values.get(key))
        if value is not None:out[key]=value
    for key in ("firmware","software_version"):
        value=_version(values.get(key),_FIRMWARE.get(model,r"(?!)"))
        if value is not None:out[key]=value
    if model in ("kaon_cg3006","kaon_cg3000"):
        cm=_version(values.get("cm_software_version"),_FIRMWARE[model])
        if cm is not None:out["cm_software_version"]=cm
    if model=="sagemcom_fast3896":
        if type(values.get("main_control_steering")) is bool:out["wifi_24_steering_enabled"]=values["main_control_steering"]
        network=values.get("network")
        if isinstance(network,dict):
            for source,target in (("wifi24_enable","wifi_24_radio_enabled"),("wifi5_enable","wifi_5_radio_enabled")):
                if type(network.get(source)) is bool:out[target]=network[source]
    hardware=_version(values.get("hardware_version"),r"[0-9]{1,3}(?:\.[0-9]{1,3}){0,2}|GCNT-R")
    if hardware is not None:out["hardware_version"]=hardware
    return out

# Complete channel measurements: never export the panel's arbitrary strings.
_CHANNEL_NUMERIC={
    "id":(0,65535),"index":(0,65535),"frequency_mhz":(0.001,10000),
    "width_mhz":(0.001,10000),"bandwidth_mhz":(0.001,10000),
    "power_dbmv":(-100,100),"snr_db":(0.001,100),
    "symbol_rate":(0,1000000000),
    "corrected":(0,2**64-1),"uncorrectable":(0,2**64-1),"unerrored":(0,2**64-1),
    "modulation_profile":(0,65535),"profile_id_31":(0,65535),
}
_INTEGERS={"id","index","corrected","uncorrectable","unerrored","modulation_profile","profile_id_31"}
_MODULATION={f"qam{n}":f"QAM{n}" for n in (4,8,16,32,64,128,256,512,1024,2048,4096,8192,16384)}
_MODULATION.update({f"{n}qam":f"QAM{n}" for n in (4,8,16,32,64,128,256,512,1024,2048,4096,8192,16384)})
_MODULATION.update({"qpsk":"QPSK","bpsk":"BPSK","ofdm":"OFDM","ofdma":"OFDMA","other":"Other","unknown":"Unknown"})
_TYPE={k.casefold():k for k in ("SC-QAM Downstream","SC-QAM Upstream","OFDM Downstream","OFDMA Upstream","SC-QAM","OFDM","OFDMA","ATDMA","TDMA","Other")}
_LOCK={k.casefold():k for k in ("Locked","Not locked","Unlocked","Lock","Not Locked")}
_BONDING={k.casefold():k for k in ("Bonded","Not bonded","Partial Service")}
_ENUMS={"type":_TYPE,"lock_status":_LOCK,"bonding":_BONDING,
        "modulation":_MODULATION,"modulation_31":_MODULATION}
def safe_channel_rows(model,raw):
    if model not in DOCSIS_MODELS or not isinstance(raw,dict):return {}
    output={}
    for group,rows in channel_rows(raw,model).items():
        cleaned=[]
        for row in rows:
            item={}
            for key,(low,high) in _CHANNEL_NUMERIC.items():
                value=row.get(key)
                if key in _INTEGERS and isinstance(value,str) and re.fullmatch(r"[0-9]{1,5}",value):
                    value=int(value)
                if type(value) not in (int,float) or not low<=value<=high or not isfinite(value):
                    continue
                if key in _INTEGERS:
                    if int(value)!=value:continue
                    value=int(value)
                if row.get("locked") is False and key in ("frequency_mhz","power_dbmv","snr_db"):continue
                if group.startswith("us") and key=="snr_db":continue
                item[key]=value
            if type(row.get("locked")) is bool:item["locked"]=row["locked"]
            for key,allowed in _ENUMS.items():
                value=row.get(key)
                if isinstance(value,str) and len(value)<=32:
                    label=allowed.get(value.strip().casefold())
                    if label:item[key]=label
            # A native profile may be an enumerated modulation label, not a number.
            if "modulation_profile" not in item:
                value=row.get("modulation_profile")
                if isinstance(value,str) and len(value)<=32 and (label:=_MODULATION.get(value.strip().casefold())):
                    item["modulation_profile"]=label
            if item:cleaned.append(item)
        output[group]=cleaned
    return output


def safe_channel_measurements(model,coordinator,raw,pending=False):
    if model not in DOCSIS_MODELS:return None
    raw=raw if isinstance(raw,dict) else {}
    age=freshness(coordinator,raw,pending)
    timestamp=_date(age.get("timestamp"))
    if timestamp is not None and datetime.fromisoformat(timestamp)>datetime.now(timezone.utc):
        timestamp=None
        age={"status":"missing"}
    return {"last_success":timestamp,"freshness":age["status"],
            "groups":safe_channel_rows(model,raw) if not pending else {k:[] for k in ("ds30","ds31","us30","us31")}}


def build_diagnostics(hass,entry):
    """No entry title/id, config, device/host ID or credentials in output."""
    model=entry_model(entry)
    coord=getattr(entry,"runtime_data",None)
    result={
        "integration":"telekom_hgw_ont","integration_version":VERSION,
        "export_schema":1,"model":model,
        "last_update_success":getattr(coord,"last_update_success",None) is True,
        "data":safe_technical_values(model,getattr(coord,"data",None)),
        "support_events":history(hass,entry),
    }
    if model=="sagemcom_fast3896":
        raw=getattr(coord,"data",None)
        network=raw.get("network") if isinstance(raw,dict) else None
        if isinstance(network,dict):
            mode={}
            for key in ("mode","legacy_mode","profile_mode"):
                value=network.get(key)
                if value in ("router","bridge"):mode[key]=value
                else:mode[key]=None
            for key in ("wifi24_operational","wifi5_operational"):
                value=network.get(key)
                mode[key]=value if type(value) is bool else None
            for key in ("wifi24_status","wifi5_status"):
                value=network.get(key)
                if isinstance(value,str) and value in ("UP","DOWN","DISABLED","DORMANT","LOWERLAYERDOWN","NOTPRESENT","ERROR","UNKNOWN"):
                    mode[key]=value
            result["cable_router_mode"]=mode
    channels=safe_channel_measurements(model,coord,getattr(coord,"data",None),bool(entry.options.get("factory_reset_pending")))
    if channels is not None:result["docsis_channels"]=channels
    try:
        from homeassistant.const import __version__ as ha_version
        value=_version(ha_version,r"[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,3}(?:[a-z][0-9]{1,4}|\.dev[0-9]{1,8})?")
        if value is not None:result["home_assistant_version"]=value
    except ImportError:
        pass
    return result

async def async_get_config_entry_diagnostics(hass,entry):
    return build_diagnostics(hass,entry)
