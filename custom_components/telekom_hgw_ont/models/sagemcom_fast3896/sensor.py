"""Sensors of the Sagemcom F@st 3896."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers import entity_registry as er

from . import Fast3896ConfigEntry
from .entity import Fast3896Entity
from .const import DOMAIN
from .network_data import NAMES, network_sensor_value

UNIT_DB = "dB"
UNIT_DBMV = "dBmV"


@dataclass(frozen=True, kw_only=True)
class Fast3896SensorDescription(SensorEntityDescription):
    """Sensor description with value and attribute getters."""

    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    needs_event_log: bool = False


def _channels(d: dict[str, Any]) -> dict[str, Any]:
    return {"downstream": d.get("downstreams"), "upstream": d.get("upstreams")}


SENSORS: tuple[Fast3896SensorDescription, ...] = (
    Fast3896SensorDescription(key="connected_clients_count",name="Igazoltan csatlakozott kliensek",icon="mdi:devices",entity_category=EntityCategory.DIAGNOSTIC,value_fn=lambda d:d.get("connected_clients_count")),
    Fast3896SensorDescription(
        key="docsis_status",
        translation_key="docsis_status",
        value_fn=lambda d: d.get("status"),
        attrs_fn=lambda d: {"boot_state": d.get("boot_state")},
    ),
    Fast3896SensorDescription(
        key="snr_min",
        translation_key="snr_min",
        native_unit_of_measurement=UNIT_DB,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.get("snr_min"),
        attrs_fn=_channels,
    ),
    Fast3896SensorDescription(
        key="ds_power_min",
        translation_key="ds_power_min",
        native_unit_of_measurement=UNIT_DBMV,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.get("ds_power_min"),
    ),
    Fast3896SensorDescription(
        key="ds_power_max",
        translation_key="ds_power_max",
        native_unit_of_measurement=UNIT_DBMV,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.get("ds_power_max"),
    ),
    Fast3896SensorDescription(
        key="us_power_min",
        translation_key="us_power_min",
        native_unit_of_measurement=UNIT_DBMV,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.get("us_power_min"),
    ),
    Fast3896SensorDescription(
        key="us_power_max",
        translation_key="us_power_max",
        native_unit_of_measurement=UNIT_DBMV,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.get("us_power_max"),
    ),
    Fast3896SensorDescription(
        key="ds_locked",
        translation_key="ds_locked",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("ds_locked"),
        attrs_fn=lambda d: {"total": d.get("ds_channels")},
    ),
    Fast3896SensorDescription(
        key="us_locked",
        translation_key="us_locked",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("us_locked"),
        attrs_fn=lambda d: {"total": d.get("us_channels")},
    ),
    Fast3896SensorDescription(
        key="uncorrectable_total",
        translation_key="uncorrectable_total",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.get("uncorrectable_total"),
        attrs_fn=lambda d: {"since_last_reboot": d.get("uncorrectable")},
    ),
    Fast3896SensorDescription(
        key="corrected",
        translation_key="corrected",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.get("corrected"),
    ),
    Fast3896SensorDescription(
        key="download_total",
        translation_key="download_total",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=2,
        value_fn=lambda d: d.get("download_total"),
        attrs_fn=lambda d: {"ethernet_ports": d.get("ethernet_ports", []), "power_sensors": d.get("power_sensors", []), "temperature_sensors": d.get("temperature_sensors", [])},
    ),
    Fast3896SensorDescription(
        key="upload_total",
        translation_key="upload_total",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=2,
        value_fn=lambda d: d.get("upload_total"),
    ),
    Fast3896SensorDescription(
        key="online_since",
        translation_key="online_since",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.get("online_since"),
    ),
    Fast3896SensorDescription(
        key="last_reboot_cause",
        translation_key="last_reboot_cause",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("last_reboot_cause"),
        attrs_fn=lambda d: {"source": d.get("last_reboot_source")},
    ),
    Fast3896SensorDescription(
        key="reboot_count",
        translation_key="reboot_count",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.get("reboot_count"),
    ),
    Fast3896SensorDescription(
        key="software_version",
        translation_key="software_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("software_version"),
    ),
    Fast3896SensorDescription(
        key="memory_used",
        translation_key="memory_used",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.get("memory_used"),
    ),
    Fast3896SensorDescription(
        key="failures_24h",
        translation_key="failures_24h",
        state_class=SensorStateClass.MEASUREMENT,
        needs_event_log=True,
        value_fn=lambda d: d.get("failures_24h"),
    ),
    Fast3896SensorDescription(
        key="last_failure",
        translation_key="last_failure",
        device_class=SensorDeviceClass.TIMESTAMP,
        needs_event_log=True,
        value_fn=lambda d: d.get("last_failure_time"),
        attrs_fn=lambda d: {"event": d.get("last_failure"), "log": d.get("log_tail")},
    ),
)


NETWORK_SENSORS = tuple(
    Fast3896SensorDescription(key="network_" + key, name=name,
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:earth" if "ipv" in key else "mdi:lan-connect",
        value_fn=lambda data, key=key: network_sensor_value(data,key))
    for key, name in NAMES.items()
)


NAT_SENSORS = (
    Fast3896SensorDescription(
        key="nat_port_mappings", name="IPv4 porttovábbítás",
        entity_category=EntityCategory.DIAGNOSTIC, icon="mdi:router-network",
        value_fn=lambda d: len((d.get("nat") or {})["port_mappings"])
            if isinstance((d.get("nat") or {}).get("port_mappings"), list) else None,
        attrs_fn=lambda d: {"port_mappings": (d.get("nat") or {}).get("port_mappings"),
                            "nat_read_only": not bool((d.get("routed_controls") or {}).get("port_forward_writable"))},
    ),
    Fast3896SensorDescription(
        key="nat_dmz", name="DMZ állapot",
        entity_category=EntityCategory.DIAGNOSTIC, icon="mdi:shield-search",
        value_fn=lambda d: {True: "Engedélyezve", False: "Letiltva",
                            "not_configured": "Nincs beállítva"}.get(
                                (d.get("nat") or {}).get("dmz_enabled")),
        attrs_fn=lambda d: {"dmz_host": (d.get("nat") or {}).get("dmz_host"),
                            "nat_read_only": not bool((d.get("routed_controls") or {}).get("dmz_writable"))},
    ),
)


GUEST_SENSORS=tuple(Fast3896SensorDescription(key="guest"+str(i)+"_"+key,name=label+" "+title,entity_category=EntityCategory.DIAGNOSTIC,icon="mdi:wifi",
      value_fn=lambda data,i=i,key=key:((data.get("routed_controls") or {}).get("guest_"+str(i)) or {}).get(key))
      for i,label in enumerate(("Vendég Wi-Fi 2,4 GHz","Vendég Wi-Fi 5 GHz"))
      for key,title in (("ssid","hálózatnév"),("enabled","SSID engedélyezve"),("mode","titkosítás"),("isolation","elkülönítés"),("ap_status","AP állapot"),("ssid_status","SSID állapot")))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Fast3896ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    legacy_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.unique_id or entry.entry_id}_network_bridge_mode")
    legacy = registry.async_get(legacy_id) if legacy_id else None
    # Older releases hid and detached this one entity. Only reverse the
    # integration's hide flag, never a user's preference or disabled state.
    # HA reattaches the existing unique_id via inherited modem DeviceInfo
    # during normal async_add_entities, preserving its registered entity_id.
    if (legacy is not None and legacy.config_entry_id == entry.entry_id
            and legacy.platform == DOMAIN
            and legacy.hidden_by == er.RegistryEntryHider.INTEGRATION):
        registry.async_update_entity(legacy_id, hidden_by=None)
    log_enabled = (coordinator.data or {}).get("event_log_enabled", True)
    async_add_entities(
        Fast3896Sensor(coordinator, desc)
        for desc in SENSORS + NETWORK_SENSORS + NAT_SENSORS + GUEST_SENSORS
        if log_enabled or not desc.needs_event_log
    )


    async_add_entities([Fast3896LastPollSensor(coordinator, LAST_POLL)])


LAST_POLL = SensorEntityDescription(
    key="last_successful_poll",
    translation_key="last_successful_poll",
    device_class=SensorDeviceClass.TIMESTAMP,
    entity_category=EntityCategory.DIAGNOSTIC,
    icon="mdi:clock-check-outline",
)


class Fast3896LastPollSensor(Fast3896Entity, SensorEntity):
    """Keep the last true poll time visible during modem connection failures."""

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self):
        return self.coordinator.last_successful_poll

    @property
    def extra_state_attributes(self):
        return {
            "modem_poll_time": True,
            "latest_attempt_ok": self.coordinator.last_update_success,
            "poll_interval_seconds": int(self.coordinator.update_interval.total_seconds()),
        }

class Fast3896Sensor(Fast3896Entity, SensorEntity):
    """A value read from the modem."""

    entity_description: Fast3896SensorDescription

    # Channel tables and log lines change every poll and would bloat the recorder.
    _unrecorded_attributes = frozenset({"downstream", "upstream", "log", "ethernet_ports", "power_sensors", "temperature_sensors", "port_mappings", "dmz_host"})

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return (self.native_value is not None
                if self.entity_description.key in {"nat_port_mappings", "nat_dmz", "network_bridge_mode",
                    "network_wifi24_enable","network_wifi5_enable","connected_clients_count"}
                else True)

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data or {})

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data or {})
