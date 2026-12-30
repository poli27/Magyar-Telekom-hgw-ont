"""Magyar Telekom gateway integration: one config entry per physical modem."""
from __future__ import annotations

import logging
from importlib import import_module

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from .support_log import record, clear, classify
from .registry import adapter, entry_model, load_runtime

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    try:
        model=entry_model(entry)
    except ValueError:
        raise ConfigEntryError("Unknown modem model; please reconfigure the integration") from None
    if not entry.unique_id:
        raise ConfigEntryError("Modem identity missing; please reconfigure the integration")
    record(hass,entry,"setup","requested")
    try:
        selected=await hass.async_add_executor_job(load_runtime,model)
        result=await selected.async_setup_entry(hass,entry)
    except Exception as err:
        record(hass,entry,"setup",classify(err));raise
    record(hass,entry,"setup","success" if result else "not_applied")
    if result:
        try:
            dashboard=await hass.async_add_executor_job(import_module,f"{__package__}.dashboard")
            await dashboard.async_add_entry(hass,entry)
        except Exception:
            _LOGGER.warning("Telekom sidebar setup failed; modem monitoring remains available")
    return result


async def async_unload_entry(hass: HomeAssistant,entry: ConfigEntry) -> bool:
    selected=await hass.async_add_executor_job(adapter,entry_model(entry))
    result=await selected.async_unload_entry(hass,entry)
    if result:
        try:
            dashboard=await hass.async_add_executor_job(import_module,f"{__package__}.dashboard")
            dashboard.async_remove_entry(hass,entry)
        except Exception:
            _LOGGER.warning("Telekom sidebar cleanup failed")
    return result


async def async_remove_entry(hass: HomeAssistant,entry: ConfigEntry) -> None:
    clear(hass,entry)
    if entry.unique_id:
        try:
            fault_report=await hass.async_add_executor_job(import_module,f"{__package__}.fault_report")
            await fault_report.purge_contact(hass,entry.unique_id)
        except Exception:
            _LOGGER.warning("Optional customer contact removal failed")
