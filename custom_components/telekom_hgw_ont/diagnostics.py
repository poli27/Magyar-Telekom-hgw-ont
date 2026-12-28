"""Export only explicit non-secret technical diagnostics for support."""
from .registry import entry_model

# No raw HTML/API responses, log lines, usernames, Wi-Fi names, keys, MACs,
# serials, IP addresses, fingerprints or config entry data are exported here.
_FIELDS={
    "model","firmware","software_version","hardware_version","uptime",
    "pon_status","gpon_state","optical_type","rx_power","tx_power",
    "bias_current","voltage","temperature","cpu_usage","memory_usage",
    "memory_used","docsis_status","ds_locked","us_locked","snr_min",
    "ds_power_min","ds_power_max","us_power_min","us_power_max",
    "corrected","uncorrectable","download_total","upload_total",
    "ds30_count","ds31_count","us_count","cable_link","reboot_count",
    "last_success","last_successful_poll","wan_rx_bytes","wan_tx_bytes",
    "bridge_status","wifi_24_radio_enabled","wifi_5_radio_enabled",
    "wifi_6_radio_enabled","wifi_24_steering_enabled",
}

async def async_get_config_entry_diagnostics(hass,entry):
    coordinator=entry.runtime_data
    values=coordinator.data or {}
    return {"model":entry_model(entry),"last_update_success":coordinator.last_update_success,
            "data":{k:v for k,v in values.items() if k in _FIELDS and not isinstance(v,(dict,list,tuple,set))}}
