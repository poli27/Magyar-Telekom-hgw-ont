"""Allowlisted read-only XMO network fields from the FAST3896 web UI."""
from __future__ import annotations

import ipaddress

if __package__:
    from .nat_data import BRIDGE_PROFILE, combined_mode, mode_value, profile_mode
else:
    from nat_data import BRIDGE_PROFILE, combined_mode, mode_value, profile_mode

CM = 'Device/IP/Interfaces/Interface[Alias="IP_CM_DATA"]'
WAN = 'Device/IP/Interfaces/Interface[Alias="IP_DATA"]'
CM4 = CM + '/IPv4Addresses/IPv4Address[Alias="IP_CM_DATA_ADDRESS"]'
WAN4 = WAN + '/IPv4Addresses/IPv4Address[Alias="IP_DATA_ADDRESS"]'
DOCSIS = "Device/Docsis/CableModem"
RADIOS = "Device/WiFi/Radios/Radio"
SSIDS = "Device/WiFi/SSIDs/SSID"

NETWORK_PATHS = {
    "cm_ipv4": CM4 + "/IPAddress",
    "cm_mask": CM4 + "/SubnetMask",
    "cm_gateway": CM4 + "/IPGateway",
    "cm_ipv6": CM + '/IPv6Addresses/IPv6Address[Alias="IPV6_CM_DATA_ADDRESS"]/IPAddress',
    "cm_ipv6_prefix": CM + '/IPv6Prefixes/IPv6Prefix[Alias="IPV6_CM_DATA_PREFIX"]/Prefix',
    "cm_mac": 'Device/Ethernet/Links/Link[Alias="ETHLNK_CM"]/MACAddress',
    "network_access": DOCSIS + "/NACO",
    "docsis_standard": DOCSIS + "/StandardSpecificationCompliant",
    "cert_30": DOCSIS + "/Certificates",
    "cert_31": DOCSIS + "/Certificates0",
    "time_server": DOCSIS + "/TimeServerIPAddress",
    "thermal": DOCSIS + "/ThermalThrottleState",
    "bridge_mode": "Device/Managers/NetworkData/BridgedMode",
    "bridge_profile": BRIDGE_PROFILE,
    "wan_ipv6_gateway": "Device/Managers/IPv6/DefaultGateway",
    "wan_ipv4": WAN4 + "/IPAddress",
    "wan_ipv4_alt": WAN + '/IPv4Addresses/IPv4Address[Alias="IP"]/IPAddress',
    "wan_mask": WAN4 + "/SubnetMask",
    "wan_gateway": WAN4 + "/IPGateway",
    "wan_dns": WAN4 + "/Dns",
    "wan_ipv6_addresses": WAN + "/IPv6Addresses",
    "wan_ipv6_prefixes": WAN + "/IPv6Prefixes",
    "wifi24_enable": RADIOS + '[Alias="RADIO2G4"]/Enable',
    "wifi5_enable": RADIOS + '[Alias="RADIO5G"]/Enable',
    "wifi24_status": RADIOS + '[Alias="RADIO2G4"]/Status',
    "wifi5_status": RADIOS + '[Alias="RADIO5G"]/Status',
    "wifi24_ssid": SSIDS + '[Alias="WL_PRIV"]/SSID',
    "wifi5_ssid": SSIDS + '[Alias="WL_VIDEO_5G"]/SSID',
    "wifi24_channel": RADIOS + '[Alias="RADIO2G4"]/Channel',
    "wifi5_channel": RADIOS + '[Alias="RADIO5G"]/Channel',
    "wifi24_bandwidth": RADIOS + '[Alias="RADIO2G4"]/OperatingChannelBandwidth',
    "wifi5_bandwidth": RADIOS + '[Alias="RADIO5G"]/OperatingChannelBandwidth',
    "wifi24_security": 'Device/WiFi/AccessPoints/AccessPoint[Alias="PRIV0"]/Security/ModeEnabled',
    "wifi5_security": 'Device/WiFi/AccessPoints/AccessPoint[Alias="VID1"]/Security/ModeEnabled',
}

MODE_STATUS_KEYS=frozenset({'bridge_mode','bridge_profile','wifi24_status','wifi5_status'})

# Never expose secret/password fields, even if returned incidentally by XMO.
NAMES = {
    "cm_ipv4": "DOCSIS kezelőhálózati IPv4",
    "cm_mask": "DOCSIS alhálózati maszk",
    "cm_gateway": "DOCSIS átjáró",
    "cm_ipv6": "DOCSIS IPv6-cím",
    "cm_ipv6_prefix": "DOCSIS IPv6 előtag",
    "cm_mac": "Kábelmodem MAC-cím",
    "network_access": "DOCSIS hálózati hozzáférés",
    "docsis_standard": "DOCSIS szabvány",
    "cert_30": "DOCSIS tanúsítvány",
    "cert_31": "DOCSIS kiegészítő tanúsítvány",
    "time_server": "DOCSIS időszerver",
    "thermal": "Hővédelmi állapot",
    "bridge_mode": "Bridge mód",
    "wan_ipv6_gateway": "Modem WAN IPv6 átjáró",
    "wan_ipv4": "Modem WAN IPv4",
    "public_ipv4": "Modem publikus IPv4",
    "wan_mask": "Modem WAN alhálózati maszk",
    "wan_gateway": "Modem WAN átjáró",
    "wan_dns": "Modem WAN DNS",
    "wan_ipv6": "Modem WAN globális IPv6",
    "wan_prefix": "Modem WAN IPv6 előtag",
    "wifi24_enable": "Wi-Fi 2,4 GHz állapot",
    "wifi5_enable": "Wi-Fi 5 GHz állapot",
    "wifi24_ssid": "Wi-Fi 2,4 GHz hálózat neve",
    "wifi5_ssid": "Wi-Fi 5 GHz hálózat neve",
    "wifi24_channel": "Wi-Fi 2,4 GHz csatorna",
    "wifi5_channel": "Wi-Fi 5 GHz csatorna",
    "wifi24_bandwidth": "Wi-Fi 2,4 GHz csatornaszélesség",
    "wifi5_bandwidth": "Wi-Fi 5 GHz csatornaszélesség",
    "wifi24_security": "Wi-Fi 2,4 GHz titkosítás",
    "wifi5_security": "Wi-Fi 5 GHz titkosítás",
}


def _scalar(value):
    if isinstance(value, (str, bool, int, float)):
        return value if not isinstance(value, str) or len(value) < 251 else value[:250]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return ", ".join(value)[:250]
    return None


def _rows(value, wrapper):
    if isinstance(value, dict):
        value = value.get(wrapper, [])
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _ip(value, version, public=False):
    if not isinstance(value, str):
        return None
    try:
        addr = ipaddress.ip_address(value.split("/")[0])
    except ValueError:
        return None
    if addr.version != version or addr.is_unspecified or (public and not addr.is_global):
        return None
    return str(addr)


def network_values(raw):
    v = {key: _scalar(raw.get(path)) for key, path in NETWORK_PATHS.items()}
    # Preserve the raw configured Enable internally for the router-mode switch,
    # but never present it as an actual radio operating state.
    legacy=v.get("bridge_mode")
    profile=v.get("bridge_profile")
    mode=combined_mode(legacy,profile)
    v["bridge_mode"]="ON" if mode=="bridge" else "OFF" if mode=="router" else None
    v["mode"]=mode
    v["legacy_mode"]=mode_value(legacy)
    v["profile_mode"]=profile_mode(profile)
    for band in ("wifi24","wifi5"):
        enabled=as_bool(v.get(band+"_enable"))
        status=radio_status(v.get(band+"_status"))
        v[band+"_enable"]=enabled
        v[band+"_status"]=status
        v[band+"_operational"]=operational_radio(mode,status,enabled)
    v["wan_ipv4"] = _ip(v.get("wan_ipv4"), 4) or _ip(v.get("wan_ipv4_alt"), 4)
    v["public_ipv4"] = _ip(v["wan_ipv4"], 4, public=True)
    addresses = _rows(raw.get(NETWORK_PATHS["wan_ipv6_addresses"]), "IPv6Addresses")
    prefixes = _rows(raw.get(NETWORK_PATHS["wan_ipv6_prefixes"]), "IPv6Prefixes")
    valid_v6 = []
    for row in addresses:
        a = _ip(row.get("IPAddress"), 6, public=True)
        if a and a not in valid_v6:
            valid_v6.append(a)
    valid_prefix = []
    for row in prefixes:
        try:
            prefix = ipaddress.IPv6Network(row.get("Prefix"), strict=False)
            if prefix.network_address.is_global:
                valid_prefix.append(str(prefix))
        except (ValueError, TypeError):
            continue
    v["wan_ipv6"] = valid_v6[0] if valid_v6 else None
    v["wan_prefix"] = valid_prefix[0] if valid_prefix else None
    # Keep modem management addresses distinct from subscriber WAN addresses.
    return {key:v.get(key) for key in (*NAMES,"mode","legacy_mode","profile_mode",
            "wifi24_status","wifi5_status","wifi24_operational","wifi5_operational")}



def valid_local_host(host):
    try:
        addr = ipaddress.IPv4Address(host)
        return any(addr in ipaddress.IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    except (ValueError, TypeError):
        return False


def as_bool(value):
    if value is True or value == 1 or str(value).strip().lower() in ("true", "1", "enabled", "on"):
        return True
    if value is False or value == 0 or str(value).strip().lower() in ("false", "0", "disabled", "off"):
        return False
    return None


def wifi_profile_valid(band, field, value):
    if band not in ("wifi24", "wifi5") or field not in ("ssid", "password") or not isinstance(value, str):
        return False
    if field == "ssid":
        try:
            return bool(value.strip()) and len(value.encode("utf-8")) <= 32 and all(ch.isprintable() for ch in value)
        except UnicodeError:
            return False
    # WPA-Personal passphrases: 8-63 printable ASCII characters.
    return 8 <= len(value) <= 63 and all(32 <= ord(ch) <= 126 for ch in value)


_MODE_UNREAD=object()


def router_mode(value,profile=_MODE_UNREAD):
    """Positive normalized snapshot, or both freshly read native fields."""
    if profile is not _MODE_UNREAD:
        return combined_mode(value,profile)=="router"
    return isinstance(value,dict) and value.get("mode")=="router" and value.get("bridge_mode")=="OFF"


_RADIO_STATES={"UP","DOWN","DISABLED","DORMANT","LOWERLAYERDOWN","NOTPRESENT","ERROR","UNKNOWN"}
_RADIO_NONOPERATIONAL={"DOWN","DISABLED","DORMANT","LOWERLAYERDOWN","NOTPRESENT"}


def radio_status(value):
    if not isinstance(value,str):return None
    value=value.strip().upper().replace("_","").replace("-","")
    return value if value in _RADIO_STATES else None


def operational_radio(mode,status,configured):
    """True only for an operational native radio in verified routed mode."""
    if status in _RADIO_NONOPERATIONAL:
        return False
    if status=="UP" and mode=="router" and configured is not False:
        return True
    # Missing/contradictory status must not invent RF transmission or an
    # inactive radio. Bridge mode alone disables controls, not evidence of RF.
    return None


def network_sensor_value(data,key):
    network=(data.get("network") or {})
    if key in ("wifi24_enable","wifi5_enable"):
        return network.get(key.replace("_enable","_operational"))
    return network.get(key)

# Only explicit advertised Personal modes and unambiguous readable boolean paths.
STEERING_PATHS = (
    "Device/WiFi/BandSteering/Enable", "Device/WiFi/BandSteering/Enabled",
    "Device/WiFi/BandSteeringEnable", "Device/WiFi/BandSteeringEnabled",
    "Device/WiFi/EnableBandSteering", "Device/WiFi/X_SAGEMCOM_BandSteering/Enable",
    "Device/WiFi/BandSteering",
)
PERSONAL_MODES = {
    "WPA2_PERSONAL", "WPA3_PERSONAL", "WPA2_WPA3_PERSONAL",
    "WPA3_PERSONAL_TRANSITION", "WPA2_WPA3_TRANSITION", "WPA_WPA2_PERSONAL",
}
def security_options(value):
    import re
    values = re.split("[,;|]", value) if isinstance(value, str) else value if isinstance(value, list) else []
    result = []
    for item in values:
        if not isinstance(item, str):
            continue
        item = item.strip()
        if item.upper().replace("-", "_").replace(" ", "_") in PERSONAL_MODES and item not in result:
            result.append(item)
    return result

def steering_path(values):
    recognized = [p for p in STEERING_PATHS if as_bool(values.get(p)) is not None]
    return recognized[0] if len(recognized) == 1 else None
