"""Whitelisted monitor-only KAON technical fields and interface counters."""
from __future__ import annotations
from dataclasses import dataclass
import re
from homeassistant.components.sensor import SensorEntity,SensorDeviceClass,SensorStateClass
from homeassistant.const import CONF_HOST,EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

@dataclass(frozen=True)
class Field:
    key:str
    name:str
    icon:str|None=None
    unit:str|None=None
    device_class:SensorDeviceClass|None=None
    state_class:SensorStateClass|None=None
    diagnostic:bool=False

M=SensorStateClass.MEASUREMENT
TI=SensorStateClass.TOTAL_INCREASING
FIELDS=(
 Field("model","Modell","mdi:router-wireless",diagnostic=True),
 Field("hardware_version","Hardververzió","mdi:chip",diagnostic=True),
 Field("firmware","Firmware","mdi:update",diagnostic=True),
 Field("cm_software_version","Kábelmodem szoftververzió","mdi:update",diagnostic=True),
 Field("build_timestamp","Firmware build dátum","mdi:calendar-clock",diagnostic=True),
 Field("docsis_version","DOCSIS szabvány","mdi:ethernet",diagnostic=True),
 Field("serial","Modem sorozatszám","mdi:identifier",diagnostic=True),
 Field("cm_mac","CM MAC-cím","mdi:identifier",diagnostic=True),
 Field("lan_mac","LAN MAC-cím","mdi:identifier",diagnostic=True),
 Field("wan_mac","WAN MAC-cím","mdi:identifier",diagnostic=True),
 Field("cm_certificate","CM tanúsítvány állapot","mdi:certificate",diagnostic=True),
 Field("uptime","Eszköz üzemidő","mdi:timer-outline","s",SensorDeviceClass.DURATION,diagnostic=True),
 Field("cm_uptime","DOCSIS üzemidő","mdi:timer-outline","s",SensorDeviceClass.DURATION,diagnostic=True),
 Field("sys_time","Rendszeridő","mdi:clock-outline",diagnostic=True),
 Field("date_time","Modem dátum és idő","mdi:clock-outline",diagnostic=True),
 Field("temperature","Kábelmodem hőmérséklet","mdi:thermometer","°C",SensorDeviceClass.TEMPERATURE,M),
 Field("network_access","DOCSIS hálózati hozzáférés","mdi:earth"),
 Field("cm_ip","DOCSIS menedzsment IP-cím","mdi:ip-network",diagnostic=True),
 Field("internet_status","Internetkapcsolat","mdi:web"),
 Field("wan_status","WAN kapcsolat állapota","mdi:web"),
 Field("wan_description","WAN leírás","mdi:wan",diagnostic=True),
 Field("wan_interface","WAN interfész","mdi:wan",diagnostic=True),
 Field("firewall","Tűzfal állapot","mdi:shield-check",diagnostic=True),
 Field("port_forward_count","Porttovábbítási szabályok","mdi:router-network"),
 Field("dmz_status","DMZ állapot","mdi:shield-alert"),
 Field("dmz_destination","DMZ cél IP","mdi:ip-network"),
 Field("nat_status","NAT állapot","mdi:router-network",diagnostic=True),
 Field("ipv6_status","IPv6 állapot","mdi:ip-network-outline",diagnostic=True),
 Field("mld_proxy","MLD proxy","mdi:router-network",diagnostic=True),
 Field("igmp_proxy","IGMP proxy","mdi:router-network",diagnostic=True),
 Field("wan_ipv4","WAN IPv4","mdi:ip-network",diagnostic=True),
 Field("wan_netmask","WAN alhálózati maszk","mdi:ip-network",diagnostic=True),
 Field("wan_gateway","WAN átjáró","mdi:router-network",diagnostic=True),
 Field("wan_ipv6","WAN IPv6","mdi:ip-network-outline",diagnostic=True),
 Field("wan_ipv6_prefix","WAN IPv6 előtag","mdi:ip-network-outline",diagnostic=True),
 Field("dns1","DNS-kiszolgáló 1","mdi:dns",diagnostic=True),
 Field("dns2","DNS-kiszolgáló 2","mdi:dns",diagnostic=True),
 Field("dns3","DNS-kiszolgáló 3","mdi:dns",diagnostic=True),
 Field("wan_duration","WAN kapcsolat időtartama","mdi:timer-outline",diagnostic=True),
 Field("wan_expires","WAN bérleti idő lejárata","mdi:clock-outline",diagnostic=True),
 Field("lan_interface","LAN interfész","mdi:lan",diagnostic=True),
 Field("lan_ipv4","LAN IPv4","mdi:ip-network",diagnostic=True),
 Field("lan_ipv6","LAN IPv6","mdi:ip-network-outline",diagnostic=True),
 Field("lan_ipv6_prefix","LAN IPv6 előtag","mdi:ip-network-outline",diagnostic=True),
 Field("downstream_channels","Letöltési csatornák","mdi:download",state_class=M),
 Field("upstream_channels","Feltöltési csatornák","mdi:upload",state_class=M),
 Field("ds30_channels","DOCSIS 3.0 letöltési csatornák","mdi:download",state_class=M),
 Field("ds31_channels","DOCSIS 3.1 letöltési csatornák","mdi:download",state_class=M),
 Field("ds_power_min","Letöltési jelszint minimum","mdi:signal","dBmV",state_class=M),
 Field("ds_power_max","Letöltési jelszint maximum","mdi:signal","dBmV",state_class=M),
 Field("snr_min","Letöltési SNR minimum","mdi:signal","dB",state_class=M),
 Field("snr_max","Letöltési SNR maximum","mdi:signal","dB",state_class=M),
 Field("us_power_min","Feltöltési jelszint minimum","mdi:signal","dBmV",state_class=M),
 Field("us_power_max","Feltöltési jelszint maximum","mdi:signal","dBmV",state_class=M),
 Field("wifi_24_steering","Band Steering állapot","mdi:wifi"),
 Field("security_log_count","Biztonsági napló bejegyzések","mdi:shield-check",state_class=M,diagnostic=True),
 Field("security_last_time","Biztonsági esemény időpont","mdi:clock-outline",diagnostic=True),
 Field("security_last_type","Biztonsági esemény típusa","mdi:shield-check",diagnostic=True),
 Field("last_success","Utolsó sikeres lekérdezés","mdi:clock-check-outline",device_class=SensorDeviceClass.TIMESTAMP,diagnostic=True),
)
STARTUP=tuple(
 Field("startup_"+key+suffix,"DOCSIS "+name+title,"mdi:network-outline",diagnostic=True)
 for key,name in (("adc","ADC"),("boot","Boot"),("connectivity","kapcsolat"),("configuration","konfiguráció"),("security","biztonság"))
 for suffix,title in ((""," állapot"),("_comment"," megjegyzés"))
)
WIFI=tuple(
 Field(prefix+"_"+key,label+" "+name,"mdi:wifi")
 for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz"),("guest_24","Vendég Wi-Fi 2,4 GHz"),("guest_5","Vendég Wi-Fi 5 GHz"))
 for key,name in (("ssid","hálózatnév"),("bssid","BSSID"),("status","hálózat engedélyezése (beállítás)"),("hidden","SSID elrejtése"),
     ("isolation","AP izoláció"),("max_clients","legnagyobb kliensszám"),("osen","OSEN"),
     ("preauth","előhitelesítés"),("reauth","újrahitelesítés"),("rekey","újrakulcsolás"),("radius_server_ip","RADIUS-kiszolgáló"),
     ("radius_server_port","RADIUS-port"),("radius_key_length","RADIUS-kulcshossz"),("pmf","PMF"),
     ("security","titkosítási mód"),("key_length","kulcshossz"),("encryption","titkosítási algoritmus"))
)
RADIO=tuple(
 Field(prefix+"_"+key,label+" "+name,"mdi:wifi")
 for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz"))
 for key,name in (("id","rádióazonosító"),("wmf","WMF"),("bandwidth","beállított sávszélesség"),("wmm","WMM"),
                 ("tx_power","adó teljesítménybeállítás"),("sideband","oldalsáv"),("airtime","airtime"),("channel","csatorna"),
                 ("bwcap","sávszélesség képesség"),("phy","PHY"),("current_bandwidth","aktuális sávszélesség"),
                 ("nmode","N mód"),("dfs","DFS"),("wmm_advanced","WMM speciális"),("obss","OBSS"),("wps","WPS állapot"))
)
_TABLES={"ds30_channels":"ds30_table","ds31_channels":"ds31_table","upstream_channels":"us_table"}

def device_info(entry,coordinator):
    data=coordinator.data or {}
    return DeviceInfo(identifiers={(DOMAIN,entry.unique_id or entry.entry_id)},name="KAON CG3000 (DOCSIS)",
                      manufacturer="KAON",model=data.get("model") or "CG3000",sw_version=data.get("firmware"),
                      configuration_url="https://"+entry.data[CONF_HOST])

class KaonSensor(CoordinatorEntity,SensorEntity):
    _attr_has_entity_name=True
    def __init__(self,coord,entry,field):
        super().__init__(coord)
        self.field=field
        self._attr_name=field.name
        self._attr_unique_id=entry.entry_id+"_"+field.key
        self._attr_icon=field.icon
        self._attr_native_unit_of_measurement=field.unit
        self._attr_device_class=field.device_class
        self._attr_state_class=field.state_class
        if field.diagnostic:self._attr_entity_category=EntityCategory.DIAGNOSTIC
        self._attr_device_info=device_info(entry,coord)
    @property
    def available(self):
        return super().available and self.field.key in (self.coordinator.data or {})
    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self.field.key)
    @property
    def extra_state_attributes(self):
        t=_TABLES.get(self.field.key)
        if t:
            return {"channels":(self.coordinator.data or {}).get(t,[])}
        return None

class InterfaceCounter(CoordinatorEntity,SensorEntity):
    _attr_has_entity_name=True
    _attr_entity_category=EntityCategory.DIAGNOSTIC
    _attr_state_class=TI
    def __init__(self,coord,entry,name,counter):
        super().__init__(coord)
        self.name_key=name
        self.counter=counter
        direction,title=counter.split("_",1)
        self._attr_name=f"{name} "+("letöltött" if direction=="rx" else "feltöltött")+" "+{"bytes":"bájtok","packets":"csomagok","errors":"hibák","drops":"eldobott csomagok"}[title]
        self._attr_icon="mdi:download" if direction=="rx" else "mdi:upload"
        self._attr_unique_id=entry.entry_id+"_iface_"+re.sub("[^a-z0-9]+","_",name.lower())+"_"+name.encode("utf-8").hex()+"_"+counter
        if title=="bytes":
            self._attr_native_unit_of_measurement="B"
            self._attr_device_class=SensorDeviceClass.DATA_SIZE
        self._attr_device_info=device_info(entry,coord)
    def _row(self):
        return next((row for row in (self.coordinator.data or {}).get("interfaces",[]) if row.get("name")==self.name_key),None)
    @property
    def available(self):
        row=self._row()
        return super().available and row is not None and self.counter in row
    @property
    def native_value(self):
        row=self._row()
        return row.get(self.counter) if row else None

async def async_setup_entry(hass,entry,async_add_entities):
    coord=entry.runtime_data
    async_add_entities([KaonSensor(coord,entry,field) for field in FIELDS+STARTUP+WIFI+RADIO])
    seen=set()
    def add_interfaces():
        new=[]
        for row in (coord.data or {}).get("interfaces",[]):
            for counter in ("rx_bytes","tx_bytes","rx_packets","tx_packets","rx_errors","tx_errors","rx_drops","tx_drops"):
                key=(row["name"],counter)
                if counter in row and key not in seen:
                    seen.add(key)
                    new.append(InterfaceCounter(coord,entry,*key))
        if new:async_add_entities(new)
    add_interfaces()
    entry.async_on_unload(coord.async_add_listener(add_interfaces))
