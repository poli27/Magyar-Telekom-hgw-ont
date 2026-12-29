"""Read-only, router-mode-guarded IPv4 NAT information for the Magyar FAST3896 UI."""
from __future__ import annotations

import ipaddress

from typing import Any

PORT_MAPPINGS = "Device/NAT/PortMappings"
BRIDGE_PROFILE = "Device/Managers/NetworkData/BridgedModeProfile"
DMZ = PORT_MAPPINGS + '/PortMapping[Service="DMZ"]'
DMZ_ENABLE = DMZ + "/Enable"
DMZ_CLIENT = DMZ + "/InternalClient"

BRIDGE_VALUES = {"true", "1", "on", "enabled", "bridge", "bridged",
                 "all_ports_bridged", "one_port_bridged"}
ROUTER_VALUES = {"false", "0", "off", "disabled", "router", "routed", "routing"}


def mode_value(value):
    """Classify only explicitly supported booleans and named profiles."""
    if value is None:
        return None
    s = str(value).strip().lower()
    if s in BRIDGE_VALUES:
        return "bridge"
    if s in ROUTER_VALUES:
        return "router"
    return None


def profile_mode(value):
    """The named routed profile is verified; unknown profiles remain unknown."""
    if not isinstance(value,str):
        return None
    v=value.strip().lower()
    if v in ("bridge","bridged","all_ports_bridged","one_port_bridged"):
        return "bridge"
    if v=="routed":
        return "router"
    return None


def combined_mode(legacy, profile):
    """Authoritative combined mode. Legacy OFF alone is unreliable on FAST3896."""
    legacy_mode=mode_value(legacy)
    native_profile=profile_mode(profile)
    if legacy_mode=="bridge" or native_profile=="bridge":
        return "bridge"
    if native_profile=="router" and (legacy in (None,"") or legacy_mode=="router"):
        return "router"
    # Unknown, omitted or contradictory non-routed evidence cannot authorize
    # router-only actions. A legacy OFF alone has been reported in bridge mode.
    return None


def nat_router_mode(legacy, profile):
    return combined_mode(legacy,profile)=="router"


def _bool(value):
    if value is True or str(value).strip().lower() in {"true", "1", "on", "enabled"}:
        return True
    if value is False or str(value).strip().lower() in {"false", "0", "off", "disabled"}:
        return False
    return None


def _text(value, limit=120):
    return value.strip()[:limit] if isinstance(value, str) else None


def _ip(value):
    if not isinstance(value, str):
        return None
    try:
        addr = ipaddress.IPv4Address(value.strip())
    except ValueError:
        return None
    return None if addr.is_unspecified else str(addr)


def _port(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        n = value
    elif isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 5:
        n = int(value)
    else:
        return None
    return n if 1 <= n <= 65535 else None


ROW_FIELDS = {"Alias", "Service", "Creator", "Enable", "Protocol",
              "InternalClient", "ExternalPort", "InternalPort"}


def _mapping_rows(value: Any):
    """Normalize documented XMO table and singleton wrappers. Unknown != empty."""
    for _ in range(3):
        if isinstance(value, dict) and "PortMappings" in value and len(value) == 1:
            value = value["PortMappings"]
        elif isinstance(value, dict) and "PortMapping" in value and len(value) == 1:
            value = value["PortMapping"]
        else:
            break
    if isinstance(value, dict) and ROW_FIELDS.intersection(value):
        value = [value]
    if not isinstance(value, list):
        return None
    rows = []
    for row in value:
        if isinstance(row, dict) and "PortMapping" in row and len(row) == 1:
            row = row["PortMapping"]
        if not isinstance(row, dict) or not ROW_FIELDS.intersection(row):
            return None
        rows.append(row)
    return rows


def parse_nat_snapshot(value, dmz_enabled=None, dmz_client=None):
    """Allowlist display fields; never return raw modem rows or infer unsupported data."""
    rows = _mapping_rows(value)
    rules = None
    dmz_rows = []
    if rows is not None:
        rules = []
        for row in rows:
            service = str(row.get("Service") or "").upper()
            creator = str(row.get("Creator") or "").upper()
            if service == "DMZ":
                dmz_rows.append(row)
                continue
            if creator == "UPNP":
                continue
            rules.append({
                "alias": _text(row.get("Alias"), 80),
                "description": _text(row.get("Description")),
                "enabled": _bool(row.get("Enable")),
                "protocol": _text(row.get("Protocol"), 24),
                "external_port": _port(row.get("ExternalPort")),
                "external_port_end": _port(row.get("ExternalPortEndRange")),
                "internal_port": _port(row.get("InternalPort")),
                "internal_client": _ip(row.get("InternalClient")),
                "remote_host": _ip(row.get("RemoteHost")),
                "external_address": _ip(row.get("ExternalAddress")),
                "status": _text(row.get("Status"), 40),
            })
    direct = _bool(dmz_enabled)
    dmz_host = None
    if len(dmz_rows) == 1:
        table = _bool(dmz_rows[0].get("Enable"))
        table_ip = _ip(dmz_rows[0].get("InternalClient"))
        direct_ip = _ip(dmz_client)
        if table is not None and direct is not None and table != direct:
            dmz_status = None
        elif table_ip is not None and direct_ip is not None and table_ip != direct_ip:
            dmz_status = None
        else:
            dmz_status = direct if direct is not None else table
            dmz_host = direct_ip or table_ip
    elif not dmz_rows and rows is not None and direct is None:
        # A successfully decoded table containing no DMZ record = not configured.
        dmz_status = "not_configured"
    elif not dmz_rows and direct is not None:
        # Direct explicitly read DMZ state can exist even if table unavailable.
        dmz_status = direct
        dmz_host = _ip(dmz_client)
    else:
        dmz_status = None
    if rules is None and dmz_status is None:
        return None
    return {"port_mappings": rules, "dmz_enabled": dmz_status, "dmz_host": dmz_host}


_PROFILE_UNREAD = object()


async def read_nat_snapshot(get_optional, legacy_mode, profile=_PROFILE_UNREAD):
    """Use the same native mode snapshot as Wi-Fi and clients when supplied."""
    if mode_value(legacy_mode) == "bridge":
        return None
    if profile is _PROFILE_UNREAD:
        profile = await get_optional(BRIDGE_PROFILE)
    if not nat_router_mode(legacy_mode, profile):
        return None
    table = await get_optional(PORT_MAPPINGS)
    # Independent optional scalar calls: a missing DMZ row is valid for NAT table display.
    enabled = await get_optional(DMZ_ENABLE)
    client = await get_optional(DMZ_CLIENT) if _bool(enabled) is not None else None
    return parse_nat_snapshot(table, enabled, client)
