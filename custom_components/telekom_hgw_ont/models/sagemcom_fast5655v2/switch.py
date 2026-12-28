"""Radio switches on the two verified independent native modem forms."""
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import CONF_HOST
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .api import FormUnavailable, MutationUncertain, Sagem5655v2Error
from .const import DOMAIN, CONF_RESET_PENDING

async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Sagem5655v2RadioSwitch(entry.runtime_data,entry,band) for band in (0,1)] + [Sagem5655v2RadioSwitch(entry.runtime_data,entry,band,guest=True) for band in (0,1)] + [Sagem5655v2RadioSwitch(entry.runtime_data,entry,0,steering=True)])

class Sagem5655v2RadioSwitch(CoordinatorEntity,SwitchEntity):
    _attr_has_entity_name=True
    _attr_icon="mdi:wifi"

    def __init__(self,coordinator,entry,band,guest=False,steering=False):
        super().__init__(coordinator)
        self.entry=entry
        self.band=band
        self.guest=guest
        self.field="steering" if steering else "radio"
        self.prefix=("wifi_24" if band==0 else "wifi_5")+("_guest" if guest else "")
        self._attr_unique_id=entry.entry_id+"_"+self.prefix+"_"+self.field+"_switch"
        self._attr_name=("Wi-Fi 2,4 GHz" if band==0 else "Wi-Fi 5 GHz")+(" vendéghálózat" if guest else " rádió")
        if steering:
            self._attr_name="Band Steering"
            self._attr_icon="mdi:wifi-cog"
        data=coordinator.data or {}
        self._attr_device_info=DeviceInfo(
            identifiers={(DOMAIN,entry.unique_id or entry.entry_id)},
            name="Sagemcom F@st 5655v2 (ONT)",
            manufacturer="Sagemcom",
            model=data.get("model") or "F@st 5655v2",
            sw_version=data.get("firmware"),
            configuration_url="http://"+entry.data[CONF_HOST],
        )

    @property
    def available(self):
        return (super().available and not self.entry.options.get(CONF_RESET_PENDING)
                and (self.coordinator.data or {}).get(self.prefix+"_"+self.field+"_writable") is True)

    @property
    def is_on(self):
        return (self.coordinator.data or {}).get(self.prefix+"_"+self.field+"_enabled")

    async def _change(self,wanted):
        if not self.available:
            raise HomeAssistantError("A modem Wi-Fi hálózata nem ellenőrzött vagy nem elérhető.")
        try:
            await self.coordinator.async_change_wifi(self.band,"guest_radio" if self.guest else self.field,wanted)
        except MutationUncertain:
            raise HomeAssistantError("A mentés eredménye bizonytalan. Ellenőrizd a modem állapotát; ne ismételd automatikusan.") from None
        except Sagem5655v2Error:
            raise HomeAssistantError("A modem Wi-Fi hálózata nem érhető el vagy az űrlap megváltozott.") from None

    async def async_turn_on(self,**kwargs):
        await self._change(True)

    async def async_turn_off(self,**kwargs):
        await self._change(False)
