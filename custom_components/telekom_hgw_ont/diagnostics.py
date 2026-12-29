"""HA diagnostics and standalone support export, explicit safe schema only."""
from __future__ import annotations

from datetime import datetime
from math import isfinite
import re

from .registry import entry_model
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
    hardware=_version(values.get("hardware_version"),r"[0-9]{1,3}(?:\.[0-9]{1,3}){0,2}|GCNT-R")
    if hardware is not None:out["hardware_version"]=hardware
    return out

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
    try:
        from homeassistant.const import __version__ as ha_version
        value=_version(ha_version,r"[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,3}(?:[a-z][0-9]{1,4}|\.dev[0-9]{1,8})?")
        if value is not None:result["home_assistant_version"]=value
    except ImportError:
        pass
    return result

async def async_get_config_entry_diagnostics(hass,entry):
    return build_diagnostics(hass,entry)
