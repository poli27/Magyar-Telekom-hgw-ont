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
 Field("rx_power_raw","Optikai vételi jelszint (nyers)","mdi:arrow-down-bold",diagnostic=True),
 Field("tx_power_raw","Optikai adási jelszint (nyers)","mdi:arrow-up-bold",diagnostic=True),
 Field("temperature_raw","Optikai hőmérséklet (nyers)","mdi:thermometer",diagnostic=True),
 Field("voltage_raw","Optikai tápfeszültség (nyers)","mdi:flash",diagnostic=True),
 Field("bias_raw","Optikai lézeráram (nyers)","mdi:current-dc",diagnostic=True),
 Field("rx_ref_min_raw","Optikai vételi referencia minimum (nyers)","mdi:signal",diagnostic=True),
 Field("rx_ref_max_raw","Optikai vételi referencia maximum (nyers)","mdi:signal",diagnostic=True),
 Field("tx_ref_min_raw","Optikai adási referencia minimum (nyers)","mdi:signal",diagnostic=True),
 Field("tx_ref_max_raw","Optikai adási referencia maximum (nyers)","mdi:signal",diagnostic=True),
 Field("wan_mode","WAN üzemmód","mdi:wan"),
 Field("wan_interfaces","WAN interfészek","mdi:wan",diagnostic=True),
 Field("wan_interface_status","WAN interfészek állapota","mdi:wan",diagnostic=True),
 Field("wifi_interfaces","Wi-Fi interfészek","mdi:wifi",diagnostic=True),
 Field("wan_media","WAN fizikai közeg","mdi:wan",diagnostic=True),
 Field("wan_ipv4_mode","WAN IPv4 üzemmód","mdi:wan",diagnostic=True),
 Field("wan_ipv4","WAN IPv4","mdi:ip-network",diagnostic=True),
 Field("wan_ipv6","WAN IPv6","mdi:ip-network",diagnostic=True),
 Field("lan_ipv4","LAN IPv4","mdi:ip-network",diagnostic=True),
 Field("lan_ipv6","LAN IPv6","mdi:ip-network",diagnostic=True),
 Field("lan_ipv6_prefix","LAN IPv6 előtag","mdi:ip-network",diagnostic=True),
 Field("lan_mask","LAN alhálózati maszk","mdi:ip-network",diagnostic=True),
 Field("lan_mac","LAN MAC","mdi:identifier",diagnostic=True),
 Field("wan_gateway","WAN IPv4 átjáró","mdi:router-network",diagnostic=True),
 Field("wan_gateway_v6","WAN IPv6 átjáró","mdi:router-network",diagnostic=True),
 Field("dns","DNS-kiszolgálók","mdi:dns",diagnostic=True),
 Field("gateway","Helyi átjáró","mdi:router-network",diagnostic=True),
 Field("bridge_status","Bridge mód","mdi:router-network",diagnostic=True),
 Field("mobile_backup","Mobil tartalékkapcsolat","mdi:signal",diagnostic=True),
 Field("voip_status","VoIP állapot","mdi:phone"),
 Field("voip_enabled","VoIP engedélyezve","mdi:phone",diagnostic=True),
 Field("dhcp_enabled","DHCP engedélyezve","mdi:ip-network",diagnostic=True),
 Field("dhcp_start","DHCP tartomány kezdete","mdi:ip-network",diagnostic=True),
 Field("dhcp_end","DHCP tartomány vége","mdi:ip-network",diagnostic=True),
 Field("dhcp_lease","DHCP bérlet időtartama","mdi:clock-outline",diagnostic=True),
 Field("wifi_enabled","Wi-Fi engedélyezve","mdi:wifi"),
 Field("wifi_extended","Wi-Fi bővítés","mdi:wifi",diagnostic=True),
 Field("wifi_24_steering","Band Steering","mdi:wifi"),
 Field("mlo_enabled","MLO","mdi:wifi",diagnostic=True),
 Field("power_radio_24","2,4 GHz rádió energia","mdi:power",diagnostic=True),
 Field("power_radio_5","5 GHz rádió energia","mdi:power",diagnostic=True),
 Field("power_standby","Készenléti állapot","mdi:power",diagnostic=True),
 Field("power_rf_over","RF állapot","mdi:power",diagnostic=True),
 Field("status","Eszköz állapot","mdi:router",diagnostic=True),
 Field("port_forward_count","Porttovábbítási szabályok","mdi:router-network",diagnostic=True),
 Field("dmz_status","DMZ állapot","mdi:shield-alert",diagnostic=True),
 Field("dmz_destination","DMZ cél IP","mdi:ip-network",diagnostic=True),
 Field("last_success","Utolsó sikeres lekérdezés","mdi:clock-check-outline",device_class=SensorDeviceClass.TIMESTAMP,diagnostic=True),
)
WIFI_FIELDS=tuple(Field(prefix+"_"+key,label+" "+title,"mdi:wifi")
    for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz"))
    for key,title in (("ssid","hálózatnév"),("bssid","BSSID"),("guest_bssid","vendég BSSID"),("guest_security","vendég titkosítás"),("channel","csatorna"),("status","rádió állapot"),("physical_radio_enabled","fizikai rádió engedélyezve (beállítás)"),("ap_status","főhálózat engedélyezve (beállítás)"),("guest_ssid","vendég hálózat neve"),("guest_enabled","vendég hálózat engedélyezve (beállítás)"),("guest_isolation","vendég elkülönítés"),("guest_main_enabled","vendéghez tartozó főhálózat engedélyezve (beállítás)"),("guest_advertisement","vendég SSID sugárzása"),("guest_max_clients","vendég max. kliensszám"),("security","titkosítás"),("bandwidth","sávszélesség"),("bandwidth_target","kért sávszélesség")))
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
            name="KAON PG2390G (ONT)",
            manufacturer="KAON",
            model=data.get("model") or "PG2390G",
            sw_version=data.get("firmware"),
            configuration_url="https://" + entry.data[CONF_HOST],
        )

    @property
    def available(self):
        return super().available and self.field.key in self.coordinator.data

    @property
    def native_value(self):
        val = self.coordinator.data.get(self.field.key)
        if isinstance(val,list):return len(val)
        if isinstance(val, str) and len(val) > 255:
            return None
        return val

    @property
    def extra_state_attributes(self):
        if self.field.key in ("wan_interfaces","wan_interface_status","wifi_interfaces"):
            return {"interfaces":(self.coordinator.data or {}).get(self.field.key,[])}
        if self.field.key=="port_forward_count":
            return {"rules":(self.coordinator.data or {}).get("port_forward_rules",[])}
        return None
