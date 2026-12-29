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

FIELDS = (
    Field("connected_clients_count", "Igazoltan csatlakozott kliensek", "mdi:devices", diagnostic=True),
    Field("model", "Modell", "mdi:router-wireless", diagnostic=True),
    Field("serial","Sorozatszám","mdi:identifier",diagnostic=True),
    Field("production_serial","Gyártási sorozatszám","mdi:identifier",diagnostic=True),
    Field("mac","MAC-cím","mdi:identifier",diagnostic=True),
    Field("gpon_serial","GPON sorozatszám","mdi:identifier",diagnostic=True),
    Field("firmware", "Firmware", "mdi:update", diagnostic=True),
    Field("software_version", "Szoftververzió", "mdi:update", diagnostic=True),
    Field("vendor", "Gyártó", "mdi:factory", diagnostic=True),
    Field("manufacturer_name", "Eszközazonosító", "mdi:identifier", diagnostic=True),
    Field("firmware_oid", "Firmware OID", "mdi:identifier", diagnostic=True),
    Field("bootloader", "Bootloader verzió", "mdi:update", diagnostic=True),
    Field("bootloader_oid", "Bootloader OID", "mdi:identifier", diagnostic=True),
    Field("hardware_version", "Hardververzió", "mdi:chip", diagnostic=True),
    Field("memory_usage", "Memóriahasználat", "mdi:memory", "%", state_class=SensorStateClass.MEASUREMENT),
    Field("cpu_usage", "Processzorhasználat", "mdi:cpu-64-bit", "%", state_class=SensorStateClass.MEASUREMENT),
    Field("reboot_cause", "Utolsó újraindítás oka", "mdi:restart", diagnostic=True),
    Field("wan_status", "Internetkapcsolat állapota", "mdi:web"),
    Field("pon_status", "Optikai kapcsolat állapota", "mdi:fiber-optic"),
    Field("optical_type", "Optikai adó-vevő típusa", "mdi:fiber-optic", diagnostic=True),
    Field("rx_power", "Optikai vételi jelszint", "mdi:arrow-down-bold", "dBm", state_class=SensorStateClass.MEASUREMENT),
    Field("tx_power", "Optikai adási jelszint", "mdi:arrow-up-bold", "dBm", state_class=SensorStateClass.MEASUREMENT),
    Field("temperature", "ONT optikai hőmérséklet", "mdi:thermometer", "°C", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT),
    Field("voltage", "Optikai tápfeszültség", "mdi:flash", "V", SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    Field("bias_current", "Lézer előfeszítő áram", "mdi:current-dc", "mA", SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
    Field("uptime", "ONT üzemideje", "mdi:timer-outline", "s", SensorDeviceClass.DURATION, diagnostic=True),
    Field("wan_uptime", "Internetkapcsolat ideje", "mdi:timer-outline", "s", SensorDeviceClass.DURATION, diagnostic=True),
    Field("wan_ipv4", "WAN IPv4", "mdi:ip-network", diagnostic=True),
    Field("wan_ipv6", "WAN IPv6", "mdi:ip-network-outline", diagnostic=True),
    Field("lan_ipv4", "LAN IPv4", "mdi:ip-network", diagnostic=True),
    Field("wan_gateway", "WAN átjáró", "mdi:router-network", diagnostic=True),
    Field("dns", "DNS-kiszolgálók", "mdi:dns", diagnostic=True),
    Field("lan_mask", "LAN alhálózati maszk", "mdi:ip-network", diagnostic=True),
    Field("dhcpv4_status", "DHCPv4 állapot", "mdi:lan-connect", diagnostic=True),
    Field("dhcpv6_status", "DHCPv6 állapot", "mdi:lan-connect", diagnostic=True),
    Field("dhcp_start", "DHCP-tartomány kezdete", "mdi:ip-network", diagnostic=True),
    Field("dhcp_end", "DHCP-tartomány vége", "mdi:ip-network", diagnostic=True),
    Field("dhcp_lease", "DHCP bérleti idő", "mdi:clock-outline", diagnostic=True),
    Field("wan_enable", "WAN engedélyezve", "mdi:web", diagnostic=True),
    Field("wan_available", "WAN elérhetőség", "mdi:web", diagnostic=True),
    Field("ppp_status", "PPP kapcsolat állapota", "mdi:wan", diagnostic=True),
    Field("diag_ipv4", "Diagnosztikai IPv4-cím", "mdi:ip-network", diagnostic=True),
    Field("next_hop_ping", "Átjáró ping", "mdi:lan-connect", diagnostic=True),
    Field("wifi_24_ssid", "Wi-Fi 2,4 GHz hálózatnév", "mdi:wifi"),
    Field("wifi_5_ssid", "Wi-Fi 5 GHz hálózatnév", "mdi:wifi"),
    Field("wifi_24_channel", "Wi-Fi 2,4 GHz csatorna", "mdi:wifi"),
    Field("wifi_5_channel", "Wi-Fi 5 GHz csatorna", "mdi:wifi"),
    Field("wifi_24_status", "Wi-Fi 2,4 GHz engedélyezve (beállítás)", "mdi:wifi"),
    Field("wifi_5_status", "Wi-Fi 5 GHz engedélyezve (beállítás)", "mdi:wifi"),
    Field("wifi_24_security", "Wi-Fi 2,4 GHz titkosítás", "mdi:shield-lock"),
    Field("wifi_5_security", "Wi-Fi 5 GHz titkosítás", "mdi:shield-lock"),
    Field("wifi_24_ap_status", "Wi-Fi 2,4 GHz AP engedélyezve (beállítás)", "mdi:wifi"),
    Field("wifi_5_ap_status", "Wi-Fi 5 GHz AP engedélyezve (beállítás)", "mdi:wifi"),
    Field("wifi_24_bandwidth", "Wi-Fi 2,4 GHz sávszélesség", "mdi:wifi"),
    Field("wifi_5_bandwidth", "Wi-Fi 5 GHz sávszélesség", "mdi:wifi"),
    Field("wifi_24_steering", "Band Steering állapot", "mdi:wifi"),
    Field("guest_24_ssid", "Vendég Wi-Fi 2,4 GHz hálózatnév", "mdi:wifi"),
    Field("guest_5_ssid", "Vendég Wi-Fi 5 GHz hálózatnév", "mdi:wifi"),
    Field("guest_24_channel", "Vendég Wi-Fi 2,4 GHz csatorna", "mdi:wifi"),
    Field("guest_5_channel", "Vendég Wi-Fi 5 GHz csatorna", "mdi:wifi"),
    Field("guest_24_ap_status", "Vendég Wi-Fi 2,4 GHz engedélyezve (beállítás)", "mdi:wifi"),
    Field("guest_5_ap_status", "Vendég Wi-Fi 5 GHz engedélyezve (beállítás)", "mdi:wifi"),
    Field("guest_24_security", "Vendég Wi-Fi 2,4 GHz titkosítás", "mdi:shield-lock"),
    Field("guest_5_security", "Vendég Wi-Fi 5 GHz titkosítás", "mdi:shield-lock"),
    Field("last_success", "Utolsó sikeres lekérdezés", "mdi:clock-check-outline", device_class=SensorDeviceClass.TIMESTAMP, diagnostic=True),
)

# Directional internet counters, and each actual diagnostics network interface.
WAN_COUNTERS = tuple(
    Field("wan_"+key+"_"+side, "WAN "+name+" "+direction, "mdi:counter",
          "B" if key=="bytes" else None,
          SensorDeviceClass.DATA_SIZE if key=="bytes" else None,
          SensorStateClass.TOTAL_INCREASING)
    for key,name in (("bytes","bájtok"),("packets","csomagok"),("errors","hibák"),
                     ("discard","eldobott csomagok"),("broadcast","broadcast csomagok"),
                     ("multicast","multicast csomagok"),("unicast","unicast csomagok"))
    for side,direction in (("rx","letöltés"),("tx","feltöltés"))
)
INTERFACE_FIELDS = tuple(
    Field(prefix+"_"+key, label+" "+name, icon, unit, cls, state_class, True)
    for prefix,label in (("net_port1","LAN 1"),("net_port2","LAN 2"),("net_port3","LAN 3"),
                         ("net_port4","LAN 4"),("net_wan","WAN"),("net_wifi24","Wi-Fi 2,4 GHz"),
                         ("net_wifi5","Wi-Fi 5 GHz"))
    for key,name,icon,unit,cls,state_class in (
        ("status","kapcsolat","mdi:lan-connect",None,None,None),
        ("speed","kapcsolati sebesség","mdi:speedometer","Mbit/s",None,SensorStateClass.MEASUREMENT),
        ("rx_bytes","vett bájtok","mdi:download","B",SensorDeviceClass.DATA_SIZE,SensorStateClass.TOTAL_INCREASING),
        ("tx_bytes","küldött bájtok","mdi:upload","B",SensorDeviceClass.DATA_SIZE,SensorStateClass.TOTAL_INCREASING),
        ("rx_packets","vett csomagok","mdi:counter",None,None,SensorStateClass.TOTAL_INCREASING),
        ("tx_packets","küldött csomagok","mdi:counter",None,None,SensorStateClass.TOTAL_INCREASING),
        ("rx_errors","vételi hibák","mdi:alert-circle-outline",None,None,SensorStateClass.TOTAL_INCREASING),
        ("tx_errors","küldési hibák","mdi:alert-circle-outline",None,None,SensorStateClass.TOTAL_INCREASING),
    )
)
WIFI_EXTRA = tuple(
    Field(prefix+"_"+key, label+" "+name, "mdi:wifi")
    for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz"),
                         ("guest_24","Vendég Wi-Fi 2,4 GHz"),("guest_5","Vendég Wi-Fi 5 GHz"))
    for key,name in (("standard","szabvány"),("requested_channel","kért csatorna"),("wps","WPS állapot"),
                     ("broadcast","SSID broadcast állapot"),("isolation","AP izoláció állapot"),
                     ("mode","üzemmód"),("frequency_band","frekvenciasáv"),("speed","rádiósebesség"),
                     ("channel_width20","csatornaszélesség-beállítás (20)"),
                     ("channel_width40","csatornaszélesség-beállítás (40)"),
                     ("channel_width160","csatornaszélesség-beállítás (160)"))
)

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    # Stable entity IDs even when supported fields become temporarily unavailable.
    async_add_entities([OntSensor(coordinator, entry, field) for field in FIELDS+WAN_COUNTERS+INTERFACE_FIELDS+WIFI_EXTRA])

class OntSensor(CoordinatorEntity, SensorEntity):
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
            name="Vantiva FGA2235 (Telekom ONT)",
            manufacturer="Vantiva (Technicolor)",
            model=data.get("model") or "FGA2235MAG",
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
