"""Radio switches on the two verified independent native modem forms."""
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import CONF_HOST
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .api import FormUnavailable, MutationUncertain, KaonError
from .const import DOMAIN, CONF_RESET_PENDING

async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([KaonRadioSwitch(entry.runtime_data,entry,band,guest) for guest in (False,True) for band in (0,1)])

class KaonRadioSwitch(CoordinatorEntity,SwitchEntity):
    _attr_has_entity_name=True
    _attr_icon="mdi:wifi"

    def __init__(self,coordinator,entry,band,guest=False):
        super().__init__(coordinator)
        self.entry=entry
        self.band=band
        self.guest=guest
        self.prefix=("wifi_24","wifi_5")[band]+("_guest" if guest else "")
        self._attr_unique_id=entry.entry_id+"_"+self.prefix+"_radio_switch"
        self._attr_name=("Wi-Fi 2,4 GHz","Wi-Fi 5 GHz")[band]+(" vendéghálózat" if guest else " főhálózat (kísérleti)")
        data=coordinator.data or {}
        self._attr_device_info=DeviceInfo(
            identifiers={(DOMAIN,entry.unique_id or entry.entry_id)},
            name="KAON PG2390G (ONT)",
            manufacturer="KAON",
            model=data.get("model") or "PG2390G",
            sw_version=data.get("firmware"),
            configuration_url="https://"+entry.data[CONF_HOST],
        )

    @property
    def available(self):
        return (super().available and not self.entry.options.get(CONF_RESET_PENDING)
                and (self.coordinator.data or {}).get(self.prefix+"_radio_writable") is True)

    @property
    def is_on(self):
        return (self.coordinator.data or {}).get(self.prefix+"_radio_enabled")

    async def _change(self,wanted):
        if not self.available:
            if self.guest:raise HomeAssistantError("A vendéghálózat nem elérhető. Csak elkülönített vendégprofil engedélyezett, bekapcsolásához a megfelelő főhálózatnak aktívnak kell lennie.")
            raise HomeAssistantError("A firmware kísérleti Wi-Fi vezérlése nem elérhető. A kezelőfelület megszakadhat; a beállításokat csak vezetékes kapcsolatról módosítsd.")
        try:
            await self.coordinator.async_change_wifi(self.band,"guest_radio" if self.guest else "radio",wanted)
        except MutationUncertain:
            raise HomeAssistantError("A mentés eredménye bizonytalan. Ellenőrizd a modem állapotát; ne ismételd automatikusan.") from None
        except KaonError:
            raise HomeAssistantError("A modem Wi-Fi hálózata nem érhető el vagy az űrlap megváltozott.") from None

    async def async_turn_on(self,**kwargs):
        await self._change(True)

    async def async_turn_off(self,**kwargs):
        await self._change(False)
