"""Local KAON CG3006 monitoring and guarded configuration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from .api import KaonClient
from .const import CONF_FINGERPRINT, CONF_RESET_PENDING, PLATFORMS
from .coordinator import KaonCoordinator

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = KaonClient(entry.data[CONF_HOST], entry.data[CONF_USERNAME],
                          entry.data[CONF_PASSWORD], entry.data[CONF_FINGERPRINT],expected_id=entry.unique_id,expected_mac=entry.data.get("cm_mac"),expected_serial=entry.data.get("cm_serial"))
    coordinator = KaonCoordinator(hass, entry, client)
    if entry.options.get(CONF_RESET_PENDING):
        # A factory reset was submitted. Do not authenticate with stale
        # credentials, even when HA reloads/restarts.
        coordinator.data={}
        coordinator.last_update_success=False
    else:
        await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True

async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded=await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        entry.runtime_data.client.close()
    return unloaded
