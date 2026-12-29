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
 Field("board_model","Alaplap modell","mdi:chip",diagnostic=True),
 Field("board_name","Alaplap típusa","mdi:chip",diagnostic=True),
 Field("hostname","Eszköz neve","mdi:identifier",diagnostic=True),
 Field("kernel","Kernel verzió","mdi:chip",diagnostic=True),
 Field("firmware","Firmware","mdi:update",diagnostic=True),
 Field("firmware_description","Firmware leírás","mdi:update",diagnostic=True),
 Field("revision","Firmware revízió","mdi:update",diagnostic=True),
 Field("firmware_target","Firmware célplatform","mdi:chip",diagnostic=True),
 Field("distribution","Operációs rendszer","mdi:update",diagnostic=True),
 Field("hardware_version","Hardververzió","mdi:chip",diagnostic=True),
 Field("cm_software_version","Kábelmodem szoftververzió","mdi:update",diagnostic=True),
 Field("docsis_version","DOCSIS szabvány","mdi:ethernet",diagnostic=True),
 Field("docsis_class","DOCSIS osztály","mdi:ethernet",diagnostic=True),
 Field("serial","Modem sorozatszám","mdi:identifier",diagnostic=True),
 Field("cm_mac","CM MAC-cím","mdi:identifier",diagnostic=True),
 Field("cm_certificate","CM tanúsítvány állapot","mdi:certificate",diagnostic=True),
 Field("uptime","Eszköz üzemidő","mdi:timer-outline","s",SensorDeviceClass.DURATION,diagnostic=True),
 Field("cm_uptime","DOCSIS üzemidő","mdi:timer-outline","s",SensorDeviceClass.DURATION,diagnostic=True),
 Field("sys_time","Rendszeridő Unix","mdi:clock-outline",diagnostic=True),
 Field("temperature","Kábelmodem hőmérséklet","mdi:thermometer","°C",SensorDeviceClass.TEMPERATURE,M),
 Field("network_access","DOCSIS hálózati hozzáférés","mdi:earth"),
 Field("cm_ip","DOCSIS menedzsment IP-cím","mdi:ip-network",diagnostic=True),
 Field("cm_ipv6","DOCSIS menedzsment IPv6","mdi:ip-network",diagnostic=True),
 Field("cm_ip_provision","DOCSIS IP kiosztás","mdi:ip-network",diagnostic=True),
 Field("cm_lease","DOCSIS DHCP bérlet","mdi:clock-outline",diagnostic=True),
 Field("cm_lease_end","DOCSIS DHCP bérlet vége","mdi:clock-outline",diagnostic=True),
 Field("startup_frequency","Kezdő frekvencia","mdi:signal",diagnostic=True),
 Field("bridge_status","Bridge mód","mdi:router-network",diagnostic=True),
 Field("memory_usage","Memóriahasználat","mdi:memory","%",state_class=M),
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
 Field("ds_unerrored","Hibátlan DOCSIS kódszavak","mdi:counter",state_class=M),
 Field("ds_corrected","Javított DOCSIS kódszavak","mdi:counter",state_class=M),
 Field("ds_uncorrectable","Javíthatatlan DOCSIS kódszavak","mdi:counter",state_class=M),
 Field("wifi_24_steering","Band Steering állapot","mdi:wifi"),
 Field("last_success","Utolsó sikeres lekérdezés","mdi:clock-check-outline",device_class=SensorDeviceClass.TIMESTAMP,diagnostic=True),
)
MEMORY=tuple(Field("memory_"+key,"Memória "+title,"mdi:memory","B",SensorDeviceClass.DATA_SIZE,diagnostic=True)
    for key,title in (("total","összes"),("free","szabad"),("shared","megosztott"),("buffered","pufferelt"),("available","elérhető"),("cached","gyorsítótárazott")))+tuple(
    Field("swap_"+key,"Lapozóterület "+title,"mdi:memory","B",SensorDeviceClass.DATA_SIZE,diagnostic=True) for key,title in (("total","összes"),("free","szabad")))+tuple(
    Field("load"+str(d),"CPU terhelés "+str(d)+" perc","mdi:gauge",state_class=M,diagnostic=True) for d in (1,5,15))
NETWORK=tuple(Field(prefix+"_"+key,label+" "+title,"mdi:ip-network",diagnostic=True)
    for prefix,label in (("wan","WAN"),("lan","LAN"))
    for key,title in (("status","állapot"),("available","elérhető"),("pending","függőben"),("proto","protokoll"),("interface","interfész"),("duration","üzemidő"),("ipv4","IPv4"),("netmask","IPv4 prefixhossz"),("gateway","átjáró"),("ipv6","IPv6"),("ipv6_prefix","IPv6 előtag")))+tuple(Field("dns"+str(i),"DNS-kiszolgáló "+str(i),"mdi:dns",diagnostic=True) for i in range(1,4))
STARTUP=tuple(Field("startup_"+key,"DOCSIS "+name,"mdi:network-outline",diagnostic=True)
    for key,name in (("downstream","letöltés"),("boot","Boot"),("connectivity","kapcsolat"),("configuration","konfiguráció"),("security","biztonság")))
WIFI=tuple(Field(prefix+"_"+key,label+" "+name,"mdi:wifi")
    for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz"))
    for key,name in (("ssid","hálózatnév"),("status","főhálózat engedélyezése (beállítás)"),("radio_status","rádió engedélyezése (beállítás)"),("hidden","SSID elrejtése"),("security","titkosítási mód"),("channel","csatorna"),("bandwidth","sávszélesség"),("tx_power","adó teljesítménybeállítás"),("nmode","rádiómód"),("country","ország"),("band","frekvenciasáv"),("interface_up","natív interfész állapot"),("isolation","izoláció"),("wmm","WMM"),("wps","WPS"),("mode","üzemmód"),("network","hálózat")))
GUESTS=tuple(Field(prefix+"_guest"+str(j)+"_"+key,label+" vendég "+str(j)+" "+name,"mdi:wifi")
    for prefix,label in (("wifi_24","Wi-Fi 2,4 GHz"),("wifi_5","Wi-Fi 5 GHz")) for j in range(1,5)
    for key,name in (("ssid","SSID"),("security","titkosítás"),("hidden","elrejtés"),("interfaceup","aktív"),("isolate","izoláció"),("disabled","letiltás")))
RADIO=()
_TABLES={"ds30_channels":"ds30_table","ds31_channels":"ds31_table","upstream_channels":"us_table"}

def device_info(entry,coordinator):
    data=coordinator.data or {}
    return DeviceInfo(identifiers={(DOMAIN,entry.unique_id or entry.entry_id)},name="KAON CG3006 (DOCSIS)",
                      manufacturer="KAON",model=data.get("model") or "CG3006",sw_version=data.get("firmware"),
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
    def __init__(self,coord,entry,name,counter):
        super().__init__(coord)
        self.name_key=name
        self.counter=counter
        if counter in ("up","carrier","type","speed","duplex","mtu"):
            title=counter
            self._attr_name=f"{name} "+{"up":"kapcsolat","carrier":"fizikai kapcsolat","type":"típus","speed":"sebesség","duplex":"duplex","mtu":"MTU"}[counter]
            self._attr_icon="mdi:lan-connect"
        else:
            direction,title=counter.split("_",1)
            self._attr_name=f"{name} "+("letöltött" if direction=="rx" else "feltöltött")+" "+{"bytes":"bájtok","packets":"csomagok","errors":"hibák","drops":"eldobott csomagok"}[title]
            self._attr_icon="mdi:download" if direction=="rx" else "mdi:upload"
            self._attr_state_class=TI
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
    async_add_entities([KaonSensor(coord,entry,field) for field in FIELDS+MEMORY+NETWORK+STARTUP+WIFI+GUESTS+RADIO])
    seen=set()
    def add_interfaces():
        new=[]
        for row in (coord.data or {}).get("interfaces",[]):
            for counter in ("rx_bytes","tx_bytes","rx_packets","tx_packets","rx_errors","tx_errors","rx_drops","tx_drops","up","carrier","type","speed","duplex","mtu"):
                key=(row["name"],counter)
                if counter in row and key not in seen:
                    seen.add(key)
                    new.append(InterfaceCounter(coord,entry,*key))
        if new:async_add_entities(new)
    add_interfaces()
    entry.async_on_unload(coord.async_add_listener(add_interfaces))
