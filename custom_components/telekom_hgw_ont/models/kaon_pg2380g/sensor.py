"""Read-only measured and diagnostic ONT sensors."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import CONF_HOST, EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

@dataclass(frozen=True)
class Field:
    key: str
    name: str
    icon: str | None = None
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    diagnostic: bool = False

FIELDS=(
 Field("connected_clients_count","Igazoltan csatlakozott kliensek","mdi:devices",diagnostic=True),
 Field("model","Modell","mdi:router-wireless",diagnostic=True),
 Field("vendor","Gyártó","mdi:factory",diagnostic=True),
 Field("firmware","Firmware","mdi:update",diagnostic=True),
 Field("hardware_version","Hardververzió","mdi:chip",diagnostic=True),
 Field("uptime","ONT üzemideje","mdi:timer-outline","s",SensorDeviceClass.DURATION,diagnostic=True),
 Field("memory_usage","Memóriahasználat","mdi:memory","%",state_class=SensorStateClass.MEASUREMENT),
 Field("memory_total","Teljes memória","mdi:memory","B",SensorDeviceClass.DATA_SIZE,diagnostic=True),
 Field("memory_free","Szabad memória","mdi:memory","B",SensorDeviceClass.DATA_SIZE,diagnostic=True),
 Field("sys_time","Rendszeridő","mdi:clock-outline",diagnostic=True),
 Field("pon_status","Optikai kapcsolat","mdi:fiber-optic"),
 Field("pon_mode","PON mód","mdi:fiber-optic",diagnostic=True),
 Field("optical_vendor","Optikai gyártó","mdi:factory",diagnostic=True),
 Field("optical_part","Optikai típus","mdi:identifier",diagnostic=True),
 Field("optical_revision","Optikai revízió","mdi:identifier",diagnostic=True),
 Field("optical_identifier","Optikai azonosító","mdi:identifier",diagnostic=True),
 Field("optical_connector","Optikai csatlakozó","mdi:fiber-optic",diagnostic=True),
 Field("nominal_rate_up","Névleges feltöltési bitráta","mdi:upload",diagnostic=True),
 Field("nominal_rate_down","Névleges letöltési bitráta","mdi:download",diagnostic=True),
 Field("rx_power","Optikai vételi jelszint","mdi:arrow-down-bold","dBm",state_class=SensorStateClass.MEASUREMENT),
 Field("tx_power","Optikai adási jelszint","mdi:arrow-up-bold","dBm",state_class=SensorStateClass.MEASUREMENT),
 Field("temperature","Optikai hőmérséklet","mdi:thermometer","°C",SensorDeviceClass.TEMPERATURE,SensorStateClass.MEASUREMENT),
 Field("voltage","Optikai tápfeszültség","mdi:flash","V",SensorDeviceClass.VOLTAGE,SensorStateClass.MEASUREMENT),
 Field("bias_current","Optikai lézer előfeszítő áram","mdi:current-dc","mA",SensorDeviceClass.CURRENT,SensorStateClass.MEASUREMENT),
 Field("wan_mode","WAN üzemmód","mdi:wan"),
 Field("wan_media","WAN fizikai közeg","mdi:wan",diagnostic=True),
 Field("wan_supported_media","Támogatott WAN fizikai közegek","mdi:wan",diagnostic=True),
 Field("wan_ipv4","WAN IPv4","mdi:ip-network",diagnostic=True),
 Field("wan_ipv6","WAN IPv6","mdi:ip-network",diagnostic=True),
 Field("wan_ipv6_ra","WAN IPv6 automatikus cím","mdi:ip-network",diagnostic=True),
 Field("dns","DNS-kiszolgálók","mdi:dns",diagnostic=True),
 Field("cpu_usage_raw","CPUUsage nyers érték","mdi:cpu-64-bit",diagnostic=True),
 Field("lan_ipv4","LAN IPv4","mdi:ip-network",diagnostic=True),
 Field("lan_mask","LAN alhálózati maszk","mdi:ip-network",diagnostic=True),
 Field("port_forward_count","Porttovábbítási szabályok","mdi:router-network",diagnostic=True),
 Field("dmz_status","DMZ állapot","mdi:shield-alert",diagnostic=True),
 Field("dmz_destination","DMZ cél IP","mdi:ip-network",diagnostic=True),
 Field("lan_mac","LAN MAC","mdi:identifier",diagnostic=True),
 Field("wifi_24_steering","Band Steering","mdi:wifi"),
 Field("last_success","Utolsó sikeres lekérdezés","mdi:clock-check-outline",device_class=SensorDeviceClass.TIMESTAMP,diagnostic=True),
)
WIFI_FIELDS=tuple(Field(prefix+"_"+key,label+" "+title,"mdi:wifi")
    for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz"),("wifi_6","Wi-Fi 6 GHz"))
    for key,title in (("ssid","hálózatnév"),("bssid","BSSID"),("ssid_status","SSID állapot"),("physical_radio_enabled","fizikai rádió engedélyezve (beállítás)"),("possible_channels","lehetséges csatornák"),("channels_in_use","használt csatornák"),("auto_channel","automatikus csatorna"),("transmit_power","adó teljesítménybeállítás"),("guest_ssid","vendég hálózatnév"),("guest_status","vendég állapot"),("guest_security","vendég titkosítás"),("guest_enabled","vendég engedélyezve"),("guest_isolation","vendég elkülönítés"),("channel","csatorna"),("status","rádió állapot"),("band","frekvenciasáv"),("ap_status","főhálózat engedélyezve (beállítás)"),("security","titkosítás"),("standard","szabvány"),("supported_standards","támogatott szabvány"),("bandwidth","sávszélesség")))
COUNTERS=tuple(Field("wan_"+side+"_bytes", "WAN "+title+" bájtok",icon,"B",SensorDeviceClass.DATA_SIZE,SensorStateClass.TOTAL_INCREASING)
    for side,title,icon in (("rx","vett","mdi:download"),("tx","küldött","mdi:upload")))
async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    # Stable entity IDs even when supported fields become temporarily unavailable.
    async_add_entities([PgSensor(coordinator, entry, field) for field in FIELDS+WIFI_FIELDS+COUNTERS])

class PgSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, field):
        super().__init__(coordinator)
        self.field = field
        self._attr_name = field.name
        self._attr_unique_id = entry.entry_id + "_" + field.key
        self._attr_icon = field.icon
        self._attr_native_unit_of_measurement = field.unit
        self._attr_device_class = field.device_class
        self._attr_state_class = field.state_class
        if field.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        data = coordinator.data
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name="KAON PG2380G (ONT)",
            manufacturer="KAON",
            model=data.get("model") or "PG2380G",
            sw_version=data.get("firmware"),
            configuration_url="https://" + entry.data[CONF_HOST],
        )

    @property
    def available(self):
        return super().available and self.field.key in self.coordinator.data

    @property
    def native_value(self):
        val = self.coordinator.data.get(self.field.key)
        if isinstance(val, str) and len(val) > 255:
            return None
        return val

    @property
    def extra_state_attributes(self):
        if self.field.key=="port_forward_count":
            return {"rules":(self.coordinator.data or {}).get("port_forward_rules",[])}
        return None
