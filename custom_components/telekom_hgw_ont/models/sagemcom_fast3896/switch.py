"""Optional Wi-Fi control, only available on a verified router-mode modem."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Fast3896ConfigEntry
from .entity import Fast3896Entity
from .network_data import as_bool, router_mode
from ...support_log import record, classify
from .api import SagemcomError, VERIFIED_CONTROL_FIRMWARE

DESCRIPTIONS = (
    (SwitchEntityDescription(key="wifi24_control", name="Wi-Fi 2,4 GHz", icon="mdi:wifi"), "wifi24_enable"),
    (SwitchEntityDescription(key="wifi5_control", name="Wi-Fi 5 GHz", icon="mdi:wifi"), "wifi5_enable"),
)


async def async_setup_entry(hass: HomeAssistant, entry: Fast3896ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(WifiSwitch(entry.runtime_data, desc, band) for desc, band in DESCRIPTIONS)
    async_add_entities(GuestSwitch(entry.runtime_data, SwitchEntityDescription(key="guest"+str(i)+"_control",name=name,icon="mdi:wifi"),i) for i,name in enumerate(("Vendég Wi-Fi 2,4 GHz","Vendég Wi-Fi 5 GHz")))


def _radio_name(base, data, success, band):
    if not success:
        return f"{base} · Nincs friss adat"
    net = (data or {}).get("network") or {}
    if net.get("mode")=="bridge":
        return f"{base} · Bridge aktív, nem módosítható"
    if not router_mode(net):
        return f"{base} · Üzemmód nem ismert"
    if as_bool(net.get(band)) is None:
        return f"{base} · Rádióadat hiányzik"
    return base


class WifiSwitch(Fast3896Entity, SwitchEntity):
    """Only sends a radio Enable command when the user explicitly toggles it."""
    def __init__(self, coordinator, desc, band):
        super().__init__(coordinator, desc)
        self._band = band
        self._base_name = desc.name
        self._attr_name = _radio_name(self._base_name, coordinator.data, coordinator.last_update_success, band)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self._update_radio_name()

    @callback
    def _update_radio_name(self):
        name = _radio_name(self._base_name, self.coordinator.data, self.coordinator.last_update_success, self._band)
        self._attr_name = name
        registry = er.async_get(self.hass)
        registered = registry.async_get(self.entity_id)
        # Update the integration's original name only when the mode changes.
        # A manually customised name is not overwritten.
        if registered is not None and registered.original_name != name:
            registry.async_update_entity(self.entity_id, original_name=name)

    @callback
    def _handle_coordinator_update(self):
        self._update_radio_name()
        super()._handle_coordinator_update()


    @property
    def available(self):
        net = (self.coordinator.data or {}).get("network") or {}
        return super().available and (self.coordinator.data or {}).get("software_version")==VERIFIED_CONTROL_FIRMWARE and (self.coordinator.data or {}).get("main_control_steering") is False and router_mode(net) and as_bool(net.get(self._band)) is not None

    @property
    def is_on(self):
        if not self.available:return None
        return as_bool(((self.coordinator.data or {}).get("network") or {}).get(self._band))

    async def _change(self, enabled):
        if not self.available:
            raise HomeAssistantError("Wi-Fi vezérlés csak router módban elérhető")
        try:
            actual = await self.coordinator.client.async_set_wifi(self._band, enabled)
        except SagemcomError as err:
            record(self.coordinator.hass,self.coordinator.config_entry,"wifi",classify(err))
            raise HomeAssistantError("A Wi-Fi változtatás nem igazolható.") from None
        if actual is not enabled:
            record(self.coordinator.hass,self.coordinator.config_entry,"wifi","unconfirmed")
            raise HomeAssistantError("A modem nem igazolta a Wi-Fi változást")
        # Update existing data without starting a second new login immediately.
        data = dict(self.coordinator.data or {})
        net = dict(data.get("network") or {})
        net[self._band] = actual
        # The command acknowledges configured Enable; no new native Status was
        # read, so keep its operating state unknown until the next real poll.
        net[self._band.replace("_enable","_operational")]=None
        net[self._band.replace("_enable","_status")]=None
        data["network"] = net
        self.coordinator.async_set_updated_data(data)
        record(self.coordinator.hass,self.coordinator.config_entry,"wifi","success")

    async def async_turn_on(self, **kwargs):
        await self._change(True)

    async def async_turn_off(self, **kwargs):
        await self._change(False)


class GuestSwitch(Fast3896Entity,SwitchEntity):
    """Only verified isolated guest SSID toggle, not the physical radio."""
    def __init__(self,coordinator,desc,band):
        super().__init__(coordinator,desc)
        self._band=band

    def _guest(self):
        data=(self.coordinator.data or {}).get("routed_controls") or {}
        serial=data.get("serial");expected=self.coordinator.config_entry.unique_id
        if not isinstance(serial,str) or not isinstance(expected,str) or serial.lower()!=expected.lower():return {}
        return data.get("guest_"+str(self._band)) or {}

    @property
    def available(self):
        net=(self.coordinator.data or {}).get("network") or {}
        return super().available and router_mode(net) and self._guest().get("writable") is True

    @property
    def is_on(self):
        return self._guest().get("enabled") if self.available else None

    async def _change(self,enabled):
        if not self.available:raise HomeAssistantError("A vendéghálózat csak ellenőrzött router módban elérhető.")
        result=await self.coordinator.async_routed_control("guest_enable",{"band":self._band,"value":enabled},True)
        if result not in ("applied","unchanged"):raise HomeAssistantError("A vendég Wi-Fi módosítása nem igazolt. Ellenőrizd a modem állapotát; ne ismételd automatikusan.")

    async def async_turn_on(self,**kwargs):await self._change(True)
    async def async_turn_off(self,**kwargs):await self._change(False)
