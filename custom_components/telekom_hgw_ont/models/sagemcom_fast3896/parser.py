"""Turns raw XMO values into the numbers the entities show.

Pure functions, no Home Assistant imports, so they can be unit tested.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, tzinfo
from typing import Any

# --------------------------------------------------------------------------- helpers


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _unwrap(value: Any, key: str) -> Any:
    """Some xpaths come back wrapped, e.g. ``{"Stats": {...}}`` or ``{"Interfaces": [...]}``."""
    if isinstance(value, dict) and key in value and len(value) == 1:
        return value[key]
    return value


def _as_list(value: Any, key: str) -> list[dict]:
    value = _unwrap(value, key)
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return []


def _is_ofdm(channel: dict) -> bool:
    """DOCSIS 3.1 OFDM (down) / OFDMA (up) channels."""
    mod = str(channel.get("Modulation", "")).lower()
    return "ofdm" in mod or (_num(channel.get("BandWidth")) or 0) > 8_000_000


# --------------------------------------------------------------------------- DOCSIS


def summarize_docsis(raw: dict[str, Any]) -> dict[str, Any]:
    """Status, channel counts, signal levels and codeword counters.

    OFDM/OFDMA channels are left out of the power and corrected-codeword figures:
    the OFDM channel corrects billions of codewords with LDPC (normal), and the
    OFDMA upstream reports a placeholder power (110) when it has no value.
    """
    ds = _as_list(raw.get("Device/Docsis/CableModem/Downstreams"), "Downstreams")
    us = _as_list(raw.get("Device/Docsis/CableModem/Upstreams"), "Upstreams")
    ds_sc = [c for c in ds if not _is_ofdm(c)]
    us_sc = [c for c in us if not _is_ofdm(c)]

    def values(channels: list[dict], key: str) -> list[float]:
        return [v for v in (_num(c.get(key)) for c in channels) if v is not None]

    snr = [v for v in values(ds, "SNR") if v > 0]
    ds_pow = values(ds_sc, "PowerLevel")
    us_pow = values(us_sc, "PowerLevel")
    uncorrectable = values(ds, "UncorrectableCodewords")
    corrected = values(ds_sc, "CorrectableCodewords")

    def rnd(v: float | None) -> float | None:
        return round(v, 1) if v is not None else None

    return {
        "status": raw.get("Device/Docsis/CableModem/Status"),
        "boot_state": raw.get("Device/Docsis/CableModem/ServerBootState"),
        "ds_channels": len(ds),
        "us_channels": len(us),
        "ds_locked": sum(1 for c in ds if c.get("LockStatus") is True),
        "us_locked": sum(1 for c in us if c.get("LockStatus") is True),
        "snr_min": rnd(min(snr)) if snr else None,
        "ds_power_min": rnd(min(ds_pow)) if ds_pow else None,
        "ds_power_max": rnd(max(ds_pow)) if ds_pow else None,
        "us_power_min": rnd(min(us_pow)) if us_pow else None,
        "us_power_max": rnd(max(us_pow)) if us_pow else None,
        "uncorrectable": int(sum(uncorrectable)) if uncorrectable else None,
        "corrected": int(sum(corrected)) if corrected else None,
        "downstreams": [_channel_row(c) for c in ds],
        "upstreams": [_channel_row(c) for c in us],
    }


def _channel_row(c: dict) -> dict[str, Any]:
    freq = _num(c.get("Frequency"))
    return {
        "id": c.get("ChannelID"),
        "docsis": "3.1" if _is_ofdm(c) else "3.0",
        "bandwidth_mhz": (_num(c.get("BandWidth")) or 0) / 1e6 or None,
        "unerrored": _num(c.get("UnerroredCodewords")),
        "symbol_rate": _num(c.get("SymbolRate")),
        "profile_id_31": c.get("ProfileID31") or None,
        "modulation_31": c.get("Modulation31") or None,
        "frequency_31": c.get("Frequency31") or None,
        "locked": c.get("LockStatus"),
        "frequency_mhz": round(freq / 1e6, 2) if freq else None,
        "modulation": c.get("Modulation"),
        "power_dbmv": _num(c.get("PowerLevel")),
        "snr_db": _num(c.get("SNR")),
        "corrected": _num(c.get("CorrectableCodewords")),
        "uncorrectable": _num(c.get("UncorrectableCodewords")),
    }


def memory_used_percent(raw_memory: Any) -> float | None:
    mem = _unwrap(raw_memory, "MemoryStatus")
    if not isinstance(mem, dict):
        return None
    free_pct = _num(mem.get("FreeMemoryPercentage"))
    if free_pct is not None:
        return round(100 - free_pct, 1)
    total, free = _num(mem.get("Total")), _num(mem.get("Free"))
    if total and free is not None:
        return round(100 * (total - free) / total, 1)
    return None


# --------------------------------------------------------------------------- traffic


def ethernet_totals(raw_interfaces: Any) -> tuple[int, int] | None:
    """Sum the byte counters of the physical Ethernet ports (``PHY*``).

    Seen from the modem, ``BytesSent`` goes to the home network (download) and
    ``BytesReceived`` comes from it (upload). In bridge mode every byte of the
    Internet connection crosses these ports. Counters reset when the modem reboots.
    """
    total_down = total_up = 0
    found = False
    for iface in _as_list(raw_interfaces, "Interfaces"):
        if not str(iface.get("Alias", "")).upper().startswith("PHY"):
            continue
        stats = _unwrap(iface.get("Stats"), "Stats")
        if not isinstance(stats, dict):
            continue
        down, up = _num(stats.get("BytesSent")), _num(stats.get("BytesReceived"))
        if down is None or up is None:
            continue
        total_down += int(down)
        total_up += int(up)
        found = True
    return (total_down, total_up) if found else None


def ethernet_ports(raw_interfaces: Any) -> list[dict]:
    """Return only physical Ethernet ports and explicitly reported values."""
    rows = []
    for iface in _as_list(raw_interfaces, "Interfaces"):
        alias = str(iface.get("Alias", ""))
        if not alias.upper().startswith("PHY"):
            continue
        stats = _unwrap(iface.get("Stats"), "Stats")
        if not isinstance(stats, dict):
            stats = {}
        def scalar(v):
            return v if isinstance(v, (str, bool, int, float)) else None
        rows.append({
            "port": alias,
            "status": scalar(iface.get("Status")),
            "enable": scalar(iface.get("Enable")),
            "speed": next((scalar(iface[k]) for k in ("CurrentBitRate", "LinkSpeed", "Speed", "BitRate") if k in iface and scalar(iface[k]) is not None), None),
            "max_bitrate": scalar(iface.get("MaxBitRate")),
            "duplex": scalar(iface.get("DuplexMode")),
            "rx_bytes": scalar(stats.get("BytesReceived")),
            "tx_bytes": scalar(stats.get("BytesSent")),
            "rx_errors": scalar(stats.get("ErrorsReceived")),
            "tx_errors": scalar(stats.get("ErrorsSent")),
        })
    return rows


def power_sensors(raw: Any) -> list[dict]:
    """TR-181 2.19 measured voltage (mV); never substitute nominal voltage."""
    obj = _unwrap(raw, "PowerStatus")
    if not isinstance(obj, dict):
        return []
    rows = obj.get("PowerSensors", obj.get("PowerSensor", []))
    if isinstance(rows, dict):
        rows = rows.get("PowerSensor", [])
    result = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        name = row.get("Name") or row.get("Alias")
        voltage = _num(row.get("Voltage"))
        status = row.get("Status")
        if not isinstance(name, str) or voltage is None or not 0 < voltage < 1000000:
            continue
        if status is not None and str(status).lower() != "enabled":
            continue
        result.append({"name": name[:100], "voltage_v": round(voltage / 1000, 3)})
    return result


def temperature_sensors(raw: Any) -> list[dict]:
    """TR-181 measured temperatures in Celsius; ignore unavailable sentinel."""
    obj = _unwrap(raw, "TemperatureStatus")
    if not isinstance(obj, dict):
        return []
    rows = obj.get("TemperatureSensors", obj.get("TemperatureSensor", []))
    if isinstance(rows, dict):
        rows = rows.get("TemperatureSensor", [])
    result = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        name = row.get("Name") or row.get("Alias")
        value = _num(row.get("Value"))
        status = row.get("Status")
        if not isinstance(name, str) or value is None or not -100 <= value <= 200:
            continue
        if status is not None and str(status).lower() != "enabled":
            continue
        result.append({"name": name[:100], "temperature_c": value})
    return result


def accumulate(state: dict[str, Any], key: str, value: int) -> int:
    """Turn a counter that resets on reboot into one that only grows.

    When the new reading is lower than the last one the modem rebooted, so the
    last reading is added to an offset. Only the traffic between the last poll
    and the reboot is lost."""
    entry = state.setdefault(key, {})
    last = entry.get("last")
    if last is not None and value < last:
        entry["offset"] = entry.get("offset", 0) + last
    entry["last"] = value
    entry["total"] = entry.get("offset", 0) + value
    return entry["total"]


# --------------------------------------------------------------------------- event log

# Login/logout lines dominate the log (thousands) and say nothing about the line.
_LOG_NOISE = re.compile(r"login|logout", re.I)
# Cable line failures: T3/T4 timeouts, loss of sync, ranging, DHCP, MDD timeout
# and CM-STATUS failure events. CM-STATUS recovery events (4, 5, 8, 10) do not count.
_LOG_FAILURE = re.compile(
    r"T3 time-out|T4 time-out|Loss of Sync|Synchronization failure|"
    r"No Ranging Response|No Maintenance Broadcasts|DHCP FAILED|"
    r"Unicast Maintenance Ranging|MDD message timeout|MDD timeout|"
    r"CM-STATUS|reset|powered up",
    re.I,
)
_CM_STATUS_RECOVERY = {4, 5, 8, 10}
_TS_FORMAT = "%d.%m.%Y %H:%M:%S"
_TS_LEN = 19
KEEP_FAILURES = timedelta(hours=48)


def is_failure(line: str) -> bool:
    if not _LOG_FAILURE.search(line):
        return False
    match = re.search(r"CM-STATUS.*Event Type Code:\s*(\d+)", line, re.I)
    if match and int(match.group(1)) in _CM_STATUS_RECOVERY:
        return False
    return True


def _line_time(line: str, tz: tzinfo) -> datetime | None:
    try:
        ts = datetime.strptime(line[:_TS_LEN], _TS_FORMAT)
    except ValueError:
        return None
    if ts.year < 2020:  # before the modem got the network time (01.01.2013)
        return None
    return ts.replace(tzinfo=tz)


def parse_event_log(
    text: str,
    seen: dict[str, str],
    now: datetime,
    tz: tzinfo,
    tail: int = 10,
) -> dict[str, Any]:
    """Count cable failures and keep the last lines of the event log.

    ``seen`` (line -> ISO timestamp) is updated in place and should be persisted:
    the modem keeps its log in RAM only, so it is lost on every power cycle."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not _LOG_NOISE.search(ln)]
    for line in lines:
        if not is_failure(line):
            continue
        ts = _line_time(line, tz)
        if ts is not None:
            seen[line] = ts.isoformat()
    for line, iso in list(seen.items()):
        try:
            if now - datetime.fromisoformat(iso) > KEEP_FAILURES:
                del seen[line]
        except ValueError:
            del seen[line]
    recent = sorted(seen.items(), key=lambda kv: kv[1])
    failures_24h = sum(
        1 for _, iso in recent if now - datetime.fromisoformat(iso) <= timedelta(hours=24)
    )
    last_line, last_iso = recent[-1] if recent else (None, None)
    return {
        "failures_24h": failures_24h,
        "last_failure": last_line[_TS_LEN:].strip() if last_line else None,
        "last_failure_time": datetime.fromisoformat(last_iso) if last_iso else None,
        "log_tail": lines[-tail:] if tail else [],
    }
