"""Magyar Telekom gateway integration: one config entry per physical modem."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from .registry import adapter, entry_model, load_runtime


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    try:
        model=entry_model(entry)
    except ValueError:
        raise ConfigEntryError("Unknown modem model; please reconfigure the integration") from None
    if not entry.unique_id:
        raise ConfigEntryError("Modem identity missing; please reconfigure the integration")
    selected=await hass.async_add_executor_job(load_runtime,model)
    return await selected.async_setup_entry(hass,entry)


async def async_unload_entry(hass: HomeAssistant,entry: ConfigEntry) -> bool:
    return await adapter(entry_model(entry)).async_unload_entry(hass,entry)
