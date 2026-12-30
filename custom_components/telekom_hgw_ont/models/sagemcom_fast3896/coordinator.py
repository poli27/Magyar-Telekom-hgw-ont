"""Data update coordinator for the Sagemcom F@st 3896."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from ...support_log import log_operation, safe_error
from .api import Fast3896Client, SagemcomAuthError, SagemcomConnectionError, SagemcomError
from .network_data import network_values, router_mode
from .const import (
    CONF_EVENT_LOG,
    CONF_SCAN_INTERVAL,
    DEFAULT_EVENT_LOG,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    STORAGE_VERSION,
)
from .parser import (
    accumulate,
    ethernet_totals,
    ethernet_ports,
    power_sensors,
    temperature_sensors,
    memory_used_percent,
    parse_event_log,
    summarize_docsis,
)

_LOGGER = logging.getLogger(__name__)

# "Online since" is now - uptime. It jitters by a few seconds between polls, so it
# only moves when the difference is larger than this (i.e. the modem rebooted).
_ONLINE_SINCE_TOLERANCE = timedelta(minutes=2)


class Fast3896Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the modem and keeps the counters that survive modem reboots."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: Fast3896Client) -> None:
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self._read_log = bool(entry.options.get(CONF_EVENT_LOG, DEFAULT_EVENT_LOG))
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._state: dict[str, Any] = {}

    async def async_load_state(self) -> None:
        self._state = await self._store.async_load() or {}

    @log_operation("poll")
    async def _async_update_data(self) -> dict[str, Any]:
        if self.config_entry.options.get("factory_reset_pending") or getattr(self,"_factory_pending",False):
            raise safe_error(UpdateFailed,"Factory reset pending; reconnect with current modem credentials",reason="maintenance_pending")
        try:
            raw = await self.client.async_poll(read_event_log=self._read_log)
        except SagemcomAuthError as err:
            raise safe_error(ConfigEntryAuthFailed,"Modem authentication failed",err) from None
        except SagemcomConnectionError as err:
            raise safe_error(UpdateFailed,"Cannot reach the modem",err) from None
        except SagemcomError as err:
            raise safe_error(UpdateFailed,"Modem response unavailable",err) from None

        now = dt_util.now()
        data = summarize_docsis(raw)
        data["network"] = network_values(raw)
        if router_mode(data["network"]):
            for key in ("client_list_status","connected_clients","connected_clients_count"):
                if key in raw:data[key]=raw[key]
            data["nat"]=raw.get("nat")
            data["routed_controls"]=raw.get("routed_controls")
        else:
            # Defensive consistency at the HA boundary, including missing
            # profile or partial native reads; never expose stale routed data.
            data["client_list_status"]="unavailable"
            data["nat"]=data["routed_controls"]=None
        data["software_version"] = raw.get("Device/DeviceInfo/SoftwareVersion")
        data["main_control_steering"] = raw.get("main_control_steering")
        data["reboot_count"] = raw.get("Device/DeviceInfo/RebootCount")
        data["last_reboot_cause"] = raw.get("Device/WatchDog/LastRebootCause")
        data["last_reboot_source"] = raw.get("Device/WatchDog/LastRebootSource")
        data["memory_used"] = memory_used_percent(raw.get("Device/DeviceInfo/MemoryStatus"))
        data["online_since"] = self._online_since(raw.get("Device/DeviceInfo/UpTime"), now)

        if data["uncorrectable"] is not None:
            data["uncorrectable_total"] = accumulate(
                self._state, "uncorrectable", data["uncorrectable"]
            )
        else:
            data["uncorrectable_total"] = None

        data["ethernet_ports"] = ethernet_ports(raw.get("ethernet"))
        data["power_sensors"] = power_sensors(raw.get("power_status"))
        data["temperature_sensors"] = temperature_sensors(raw.get("temperature_status"))
        totals = ethernet_totals(raw.get("ethernet"))
        if totals is not None:
            data["download_total"] = accumulate(self._state, "download", totals[0])
            data["upload_total"] = accumulate(self._state, "upload", totals[1])
        else:
            data["download_total"] = data["upload_total"] = None

        data["event_log_enabled"] = self._read_log
        data["event_log_error"] = raw.get("event_log_error")
        if raw.get("event_log") is not None:
            seen = self._state.setdefault("failures_seen", {})
            data.update(
                parse_event_log(raw["event_log"], seen, now, dt_util.get_default_time_zone())
            )
        else:
            data.update(
                {"failures_24h": None, "last_failure": None, "last_failure_time": None, "log_tail": []}
            )

        self._state["last_successful_poll"] = now.isoformat()
        self._store.async_delay_save(lambda: self._state, 30)
        return data


    @property
    def last_successful_poll(self) -> datetime | None:
        """Timestamp of the last completed modem poll, also retained on failure."""
        value = self._state.get("last_successful_poll")
        return dt_util.parse_datetime(value) if isinstance(value, str) else None

    def _online_since(self, uptime: Any, now: datetime) -> datetime | None:
        try:
            seconds = int(float(uptime))
        except (TypeError, ValueError):
            return None
        candidate = (now - timedelta(seconds=seconds)).replace(microsecond=0)
        previous = self._state.get("online_since")
        if previous:
            try:
                prev_dt = datetime.fromisoformat(previous)
            except ValueError:
                prev_dt = None
            if prev_dt and abs(candidate - prev_dt) < _ONLINE_SINCE_TOLERANCE:
                return prev_dt
        self._state["online_since"] = candidate.isoformat()
        return candidate


    @log_operation("routed_control")
    async def async_routed_control(self, action, values, confirmed):
        data = (self.data or {}).get("routed_controls") or {}
        serial = data.get("serial")
        expected = self.config_entry.unique_id
        if confirmed is not True or not self.last_update_success or not isinstance(serial,str) or not isinstance(expected,str) or serial.lower() != expected.lower() or not data.get("cm_mac"):
            return "unavailable"
        result = await self.client.async_routed_control({"action":action,"data":values,"confirmed":True,"serial":serial,"cm_mac":data["cm_mac"]})
        if result in ("applied","unchanged"):
            await self.async_request_refresh()
        return result
