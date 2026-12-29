"""Explicit modem restart control."""
from __future__ import annotations

import logging
import time

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Fast3896ConfigEntry
from ...support_log import record, classify
from .api import SagemcomError
from .entity import Fast3896Entity

_LOGGER = logging.getLogger(__name__)

RESTART = ButtonEntityDescription(
    key="restart",
    translation_key="restart",
    device_class=ButtonDeviceClass.RESTART,
    entity_category=EntityCategory.CONFIG,
    icon="mdi:restart",
)

async def async_setup_entry(
    hass: HomeAssistant,
    entry: Fast3896ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([Fast3896RestartButton(entry.runtime_data, RESTART)])


class Fast3896RestartButton(Fast3896Entity, ButtonEntity):
    """Restart only when explicitly pressed; never retry the command."""

    def __init__(self, coordinator, description):
        super().__init__(coordinator, description)
        self._last_request = None

    async def async_press(self) -> None:
        now = time.monotonic()
        if self._last_request is not None and now - self._last_request < 180:
            raise HomeAssistantError("Már indult újraindítási kérés. Várj legalább 3 percet.")
        self._last_request = now
        try:
            await self.coordinator.client.async_reboot()
        except (SagemcomError, TimeoutError) as err:
            record(self.coordinator.hass,self.coordinator.config_entry,"maintenance",classify(err))
            raise HomeAssistantError("Nem igazolható a modem újraindítása. Ne ismételd meg azonnal.") from None
        record(self.coordinator.hass,self.coordinator.config_entry,"maintenance","requested")
        _LOGGER.warning("Modem restart explicitly requested")
