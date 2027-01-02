"""Optional customer profile and deliberately local, editable fault-report draft."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from hashlib import sha256
from math import isfinite
import re
import unicodedata

from .dashboard_data import freshness
from .diagnostics import safe_technical_values, safe_channel_rows, _STATUSES
from .registry import DOMAIN, MODELS, entry_model
from .support_log import VERSION, history, STAGES, REASONS, OPERATIONS

RECIPIENT = "ugyfelszolgalat@telekom.hu"
ONLINE_REPORT = "https://www.telekom.hu/lakossagi/ugyintezes/problemam-van"
FIELDS = {"mt_id": ("MT ügyfél-azonosító", 64), "name": ("Név", 120),
          "address": ("Telepítési cím", 240), "phone": ("Visszahívási telefonszám", 40),
          "email": ("Kapcsolattartó e-mail", 160)}
PENDING_OR_MISSING = {"pending", "missing"}
STATUS_LABELS = {"fresh": "Friss", "failed": "Utolsó lekérdezés sikertelen, korábbi adat",
                 "stale": "30 percnél régebbi adat", "missing": "Nincs igazolt mérés",
                 "pending": "Gyári visszaállítás után újracsatlakozás szükséges"}
PON_LABELS = {"rx_power": ("Vételi optikai teljesítmény", "dBm"),
              "tx_power": ("Adási optikai teljesítmény", "dBm"),
              "bias_current": ("Lézer előfeszítő áram", "mA"),
              "voltage": ("Tápfeszültség", "V"),
              "temperature": ("Hőmérséklet", "°C")}
STATUS_FIELDS = ("cable_link", "docsis_status", "pon_status", "gpon_state", "bridge_status", "optical_type",
                 "wan_status", "internet_status", "network_access", "ppp_status", "wan_up", "wan_available", "status", "boot_state")
REPORT_STATUSES = _STATUSES | {"DISCONNECTED", "CONNECTED", "ENABLED", "DISABLED", "No Signal", "Allowed", "Not allowed", "Operational", "OPERATIONAL", "ONLINE", "OFFLINE", "Registered", "REGISTERED", "REGISTRATION", "RANGING", "SEARCHING", "INIT"}
PON_RANGES = {"rx_power":(-98,30),"tx_power":(-98,30),"temperature":(-40,120),
              "voltage":(0.001,20),"bias_current":(0,1000)}
TECH_FIELDS = {"uptime":("Üzemidő (s)",0,2**32),"cm_uptime":("Kábelmodem üzemidő (s)",0,2**32),
               "ds_locked":("DS zárolt csatornák",0,512),"us_locked":("US zárolt csatornák",0,512),
               "downstream_channels":("DS csatornák",0,512),"upstream_channels":("US csatornák",0,512),
               "snr_min":("Legkisebb SNR (dB)",0.001,100),"ds_power_min":("DS minimum (dBmV)",-100,100),
               "ds_power_max":("DS maximum (dBmV)",-100,100),"us_power_min":("US minimum (dBmV)",-100,100),
               "us_power_max":("US maximum (dBmV)",-100,100),"corrected":("Javított kódszavak",0,2**64-1),
               "uncorrectable":("Javíthatatlan kódszavak",0,2**64-1)}
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\Z")
# Local data is intentionally outside entry.data/options and HA diagnostic output.
def validate_contact(data):
    if not isinstance(data, dict) or set(data) - set(FIELDS):
        raise ValueError("Invalid contact data")
    out = {}
    for key, (_, limit) in FIELDS.items():
        value = data.get(key, "")
        if not isinstance(value, str) or len(value) > limit or any(unicodedata.category(c).startswith("C") for c in value):
            raise ValueError("Invalid contact data")
        value = value.strip()
        if key == "email" and value and not EMAIL.fullmatch(value):
            raise ValueError("Invalid contact data")
        if value:
            out[key] = value
    return out


def _store(hass, identifier):
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("Missing modem identity")
    from homeassistant.helpers.storage import Store
    token = sha256(identifier.encode("utf-8")).hexdigest()
    return Store(hass, 1, f"{DOMAIN}.customer_contact.{token}", private=True, atomic_writes=True)


def _lock(hass, identifier):
    if not isinstance(identifier,str) or not identifier:
        raise ValueError("Missing modem identity")
    token=sha256(identifier.encode("utf-8")).hexdigest()
    return hass.data.setdefault(f"{DOMAIN}.customer_contact_locks",{}).setdefault(token,asyncio.Lock())


async def _load_profile(hass, identifier):
    data=await _store(hass,identifier).async_load()
    if data is None or data=={}:
        return {},False
    if not isinstance(data,dict) or set(data)!={"contact","dismissed"} or type(data["dismissed"]) is not bool:
        raise ValueError("Invalid local contact profile")
    return validate_contact(data["contact"]),data["dismissed"]


async def load_contact(hass, identifier):
    async with _lock(hass,identifier):
        contact,_=await _load_profile(hass,identifier)
        return contact


async def save_contact(hass, identifier, data):
    contact=validate_contact(data)
    async with _lock(hass,identifier):
        await _store(hass,identifier).async_save({"contact":contact,"dismissed":True})
    return contact


async def delete_contact(hass, identifier):
    """Remove personal data but remember the user's explicit preference."""
    await save_contact(hass,identifier,{})


async def purge_contact(hass, identifier):
    """Remove entire profile (including no-PII marker) on entry removal."""
    async with _lock(hass,identifier):
        await _store(hass,identifier).async_remove()


async def offer_contact(hass, identifier):
    """No personal information leaves storage; only a yes/no first-use flag."""
    async with _lock(hass,identifier):
        contact,dismissed=await _load_profile(hass,identifier)
        return not contact and not dismissed


async def dismiss_contact(hass, identifier):
    async with _lock(hass,identifier):
        contact,dismissed=await _load_profile(hass,identifier)
        if not dismissed:
            await _store(hass,identifier).async_save({"contact":contact,"dismissed":True})


def _number(value, minimum, maximum):
    if type(value) not in (int, float) or not minimum <= value <= maximum or not isfinite(value):
        return None
    return value


def _display(value):
    return "—" if value is None else str(value)


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds") if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def build_report(hass, entry, *, contact=None, now=None):
    """Use only allowlisted coordinator fields. Never include a raw modem log."""
    model = entry_model(entry)
    coord = getattr(entry, "runtime_data", None)
    raw = getattr(coord, "data", None)
    raw = raw if isinstance(raw, dict) else {}
    pending = bool(entry.options.get("factory_reset_pending"))
    now = now or datetime.now(timezone.utc)
    age = freshness(coord, raw, pending, now=now)
    measurement_time = _timestamp(age.get("timestamp"))
    if measurement_time and datetime.fromisoformat(measurement_time)>now:
        age={"status":"missing","timestamp":None}
        measurement_time=None
    technical = safe_technical_values(model, raw)
    lines = ["Tisztelt Telekom Ügyfélszolgálat!", "",
             "Az otthoni szolgáltatásommal kapcsolatban szeretnék hibát bejelenteni.", "",
             "Hiba leírása és kezdete: [Kérlek, egészítsd ki ezt a mezőt!]", "",
             "Műszaki adatok (Home Assistant, helyi modemlekérdezés):",
             f"Eszköz: {MODELS[model]}",
             f"Firmware: {technical.get('cm_software_version') or technical.get('firmware') or technical.get('software_version') or 'nem áll rendelkezésre'}",
             f"Integráció: {VERSION}",
             f"Jelentés készítése (UTC): {now.astimezone(timezone.utc).isoformat(timespec='seconds')}",
             f"Utolsó sikeres lekérdezés (UTC): {_display(measurement_time)}",
             f"Adatfrissesség: {STATUS_LABELS.get(age.get('status'), 'Ismeretlen')}"]
    if age["status"] in PENDING_OR_MISSING:
        lines.append("Igazolt mérési időpont hiányában jelszinteket nem közlünk.")
    else:
        if age["status"] != "fresh":
            lines.append("FIGYELEM: az alábbi értékek korábbi mérésből származnak; a jelenlegi állapotot nem igazolják.")
        if model=="sagemcom_fast3896" and isinstance(raw.get("network"),dict):
            network=raw["network"]
            mode=network.get("mode")
            if mode in ("bridge","router"):
                lines.append(f"Kábelmodem üzemmód: {mode}")
            else:
                lines.append("Kábelmodem üzemmód: nem igazolt")
        for key in STATUS_FIELDS:
            value=raw.get(key)
            if type(value) is bool or isinstance(value,str) and value in REPORT_STATUSES:
                lines.append(f"{key}: {value}")
        for key,(label,minimum,maximum) in TECH_FIELDS.items():
            value=_number(raw.get(key),minimum,maximum)
            if value is not None:
                lines.append(f"{label}: {value}")
        for key, (label, unit) in PON_LABELS.items():
            value = _number(technical.get(key), *PON_RANGES[key])
            if value is not None and model not in ("sagemcom_fast3896", "kaon_cg3000", "kaon_cg3006", "kaon_pg2390g"):
                lines.append(f"{label}: {value} {unit}")
        if model == "kaon_pg2390g":
            # Firmware reports raw optical fields with unverified units; don't
            # invent a conversion or label raw zero as a measurement.
            lines.append("Optikai mérési egységek ezen a firmware-en nem igazoltak.")
        for group, rows in safe_channel_rows(model, raw).items():
            if not rows:
                continue
            lines.append(f"\nDOCSIS {group[:2].upper()} {group[2]}.{group[3]}: CH | MHz | dBmV | SNR dB | zárolva | moduláció/profil | hibátlan | javított | javíthatatlan")
            for row in rows:
                channel = _number(row.get("id"), 0, 65535)
                if channel is None:
                    channel = _number(row.get("index"), 0, 65535)
                frequency = _number(row.get("frequency_mhz"), 0, 10000)
                power = _number(row.get("power_dbmv"), -100, 100)
                snr = _number(row.get("snr_db"), 0.001, 100) if group.startswith("ds") else None
                locked = row.get("locked")
                if locked is False:
                    frequency = power = snr = None
                lines.append(" | ".join(map(_display, (channel, frequency, power, snr,
                    "igen" if locked is True else "nem" if locked is False else None,
                    row.get("modulation") or row.get("modulation_31") or row.get("modulation_profile",row.get("profile_id_31")),
                    row.get("unerrored"),row.get("corrected"),row.get("uncorrectable")))))
    errors = []
    for item in history(hass, entry):
        # Even the internal ring gets explicit validation at this boundary.
        if (item.get("outcome") == "error" and item.get("stage") in STAGES
                and item.get("reason") in REASONS and isinstance(item.get("code"), str)
                and re.fullmatch(r"HGW-1(?:0[1-9]|1[0-8])", item["code"])
                and (stamp := _timestamp(item.get("timestamp")))):
            operation=item.get("operation")
            scope=operation if operation in OPERATIONS else item["stage"]
            errors.append(f"{stamp}: {item['code']} ({scope}/{item['reason']})")
    if errors:
        lines.extend(["", "Legutóbbi helyi integrációs hibák (nem szolgáltatói hibakódok):", *errors[-20:]])
    if contact is not None:
        checked = validate_contact(contact)
        if checked:
            lines.extend(["", "Az ügyfél által engedélyezett kapcsolattartási adatok:"])
            lines.extend(f"{label}: {checked[key]}" for key, (label, _) in FIELDS.items() if key in checked)
    lines.extend(["", "Kérem a hiba kivizsgálását.", "Köszönöm!"])
    return {"recipient": RECIPIENT, "subject": "Otthoni szolgáltatás hibabejelentése",
            "body": "\n".join(lines), "includes_contact": bool(contact)}
