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
    Field("model","Modell","mdi:router-wireless",diagnostic=True),
    Field("model_number","Modellszám","mdi:identifier",diagnostic=True),
    Field("firmware","Firmware","mdi:update",diagnostic=True),
    Field("vendor","Gyártó","mdi:factory",diagnostic=True),
    Field("hardware_version","Hardververzió","mdi:chip",diagnostic=True),
    Field("internal_firmware","Belső firmware","mdi:update",diagnostic=True),
    Field("bootloader","Bootloader","mdi:update",diagnostic=True),
    Field("wan_provisioning","WAN provisioning mód","mdi:wan",diagnostic=True),
    Field("mode","Üzemmód","mdi:router",diagnostic=True),
    Field("uptime","ONT üzemideje","mdi:timer-outline","s",SensorDeviceClass.DURATION,diagnostic=True),
    Field("reboot_count","Újraindítások száma","mdi:restart",diagnostic=True),
    Field("cpu_usage","Processzorhasználat","mdi:cpu-64-bit","%",state_class=SensorStateClass.MEASUREMENT),
    Field("memory_usage","Memóriahasználat","mdi:memory","%",state_class=SensorStateClass.MEASUREMENT),
    Field("memory_total","Teljes memória (nyers érték)","mdi:memory",diagnostic=True),
    Field("memory_free","Szabad memória (nyers érték)","mdi:memory",diagnostic=True),
    Field("load1","CPU terhelés 1 perc","mdi:gauge",diagnostic=True),
    Field("load5","CPU terhelés 5 perc","mdi:gauge",diagnostic=True),
    Field("load15","CPU terhelés 15 perc","mdi:gauge",diagnostic=True),
    Field("pon_status","Optikai kapcsolat","mdi:fiber-optic"),
    Field("catv_status","CATV kapcsolat","mdi:television",diagnostic=True),
    Field("catv_rx_raw","CATV optikai vételi szint (nyers érték)","mdi:television",diagnostic=True),
    Field("catv_voltage_raw","CATV feszültség (nyers érték)","mdi:television",diagnostic=True),
    Field("gpon_state","GPON állapot","mdi:fiber-optic"),
    Field("optical_alarm","Optikai riasztás","mdi:alert-circle"),
    Field("optical_vendor","Optikai gyártó","mdi:factory",diagnostic=True),
    Field("optical_part","Optikai típusszám","mdi:identifier",diagnostic=True),
    Field("rx_power","Optikai vételi jelszint","mdi:arrow-down-bold","dBm",state_class=SensorStateClass.MEASUREMENT),
    Field("tx_power","Optikai adási jelszint","mdi:arrow-up-bold","dBm",state_class=SensorStateClass.MEASUREMENT),
    Field("temperature","Optikai hőmérséklet","mdi:thermometer","°C",SensorDeviceClass.TEMPERATURE,SensorStateClass.MEASUREMENT),
    Field("voltage","Optikai tápfeszültség","mdi:flash","V",SensorDeviceClass.VOLTAGE,SensorStateClass.MEASUREMENT),
    Field("bias_current","Optikai lézer előfeszítő áram","mdi:current-dc","mA",SensorDeviceClass.CURRENT,SensorStateClass.MEASUREMENT),
    Field("ppp_status","PPP kapcsolat","mdi:wan"),
    Field("ppp_error","PPP utolsó hiba","mdi:alert-circle",diagnostic=True),
    Field("ppp_local_ip","PPP helyi IP","mdi:ip-network",diagnostic=True),
    Field("ppp_remote_ip","PPP távoli IP","mdi:ip-network",diagnostic=True),
    Field("ppp_dns","PPP DNS","mdi:dns",diagnostic=True),
    Field("wifi_24_steering","Band Steering","mdi:wifi"),
    Field("port_forward_count","Porttovábbítási szabályok","mdi:router-network"),
    Field("dmz_status","DMZ állapot","mdi:shield-alert"),
    Field("dmz_destination","DMZ cél IP","mdi:ip-network"),
    Field("last_success","Utolsó sikeres lekérdezés","mdi:clock-check-outline",device_class=SensorDeviceClass.TIMESTAMP,diagnostic=True),
)
IP_FIELDS=tuple(Field(prefix+"_"+key,label+" "+title,"mdi:ip-network",diagnostic=True)
    for prefix,label in (("lan","LAN"),("wan","WAN"))
    for key,title in (("status","állapot"),("ipv4","IPv4-cím"),("ipv6","IPv6-cím"),("ipv6_prefix","IPv6-előtag"),("mask","alhálózati maszk"),("gateway","átjáró"),("dns","DNS")))
WIFI_FIELDS=tuple(Field(prefix+"_"+key,label+" "+title,"mdi:wifi")
    for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz"))
    for key,title in (("ssid","hálózatnév"),("guest_ssid","vendég hálózat neve"),("guest_enabled","vendég hálózat engedélyezve (beállítás)"),("guest_security","vendég titkosítás"),("guest_subnet","vendég alhálózat"),("guest_isolation","vendég elkülönítés"),("guest_status","vendég AP állapot"),("guest_ssid_status","vendég SSID állapot"),("channel","csatorna"),("status","állapot"),("ap_status","AP állapot"),("security","titkosítás"),("standard","szabvány"),("bandwidth","sávszélesség")))
INTERFACE_FIELDS=tuple(Field(prefix+"_"+key,label+" "+title,"mdi:lan-connect",unit,diagnostic=True)
    for prefix,label in [("eth"+str(i),"LAN "+str(i)) for i in range(1,5)]+[("hpna","HPNA")] for key,title,unit in (("status","kapcsolat",None),("speed","sebesség","Mbit/s"),("duplex","duplex",None)))
COUNTERS=tuple(Field(prefix+"_"+side+"_"+unit.lower(), label+" "+direction+" "+title,"mdi:counter",
    "B" if unit=="Bytes" else None,SensorDeviceClass.DATA_SIZE if unit=="Bytes" else None,SensorStateClass.TOTAL_INCREASING,True)
    for prefix,label in [("optical","Optikai")]+[("eth"+str(i),"LAN "+str(i)) for i in range(1,5)]+[("hpna","HPNA")]
    for side,direction in (("rx","vett"),("tx","küldött"))
    for unit,title in (("Bytes","bájtok"),("Packets","csomagok"),("Errors","hibák")))
async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    # Stable entity IDs even when supported fields become temporarily unavailable.
    async_add_entities([Sagem5655v2Sensor(coordinator, entry, field) for field in FIELDS+IP_FIELDS+WIFI_FIELDS+INTERFACE_FIELDS+COUNTERS])

class Sagem5655v2Sensor(CoordinatorEntity, SensorEntity):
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
            name="Sagemcom F@st 5655v2 (ONT)",
            manufacturer="Sagemcom",
            model=data.get("model") or "Fast5655v2AC",
            sw_version=data.get("firmware"),
            configuration_url="http://" + entry.data[CONF_HOST],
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
