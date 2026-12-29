"""Polling coordinator; user-initiated writes are explicit and serialized."""
from __future__ import annotations

import logging
from datetime import timedelta
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from ...support_log import log_operation, safe_error
from .api import KaonClient, AuthenticationError, KaonError
from .const import DOMAIN, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, CONF_RESET_PENDING

_LOGGER = logging.getLogger(__name__)

class KaonCoordinator(DataUpdateCoordinator):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: KaonClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))))
        self.client = client
        self.entry = entry

    @log_operation("poll")
    async def _async_update_data(self):
        if self.entry.options.get(CONF_RESET_PENDING):
            raise safe_error(UpdateFailed,"modem factory reset pending; use the Reconnect options after reset",reason="maintenance_pending")
        try:
            return await self.hass.async_add_executor_job(self.client.poll)
        except AuthenticationError as err:
            raise safe_error(ConfigEntryAuthFailed,"modem authentication failed",err) from None
        except KaonError as err:
            raise safe_error(UpdateFailed,"modem could not return a valid response",err) from None


    @log_operation("wifi")
    async def async_change_wifi(self,band,field,wanted):
        if self.entry.options.get(CONF_RESET_PENDING):
            raise KaonError("modem factory reset pending")
        result = await self.hass.async_add_executor_job(self.client.change_wifi,band,field,wanted)
        # Read-only refresh after a verified save. No mutation auto-retry.
        await self.async_request_refresh()
        return result

    @log_operation("maintenance")
    async def async_system_action(self,action,confirmed):
        if self.entry.options.get(CONF_RESET_PENDING):
            raise KaonError("modem factory reset pending")
        result=await self.hass.async_add_executor_job(self.client.system_action,action,confirmed)
        self.async_set_update_error(UpdateFailed("modem maintenance pending"))
        return result

    @log_operation("nat")
    async def async_change_port_forward(self,action,rule):
        if self.entry.options.get(CONF_RESET_PENDING):raise KaonError("modem factory reset pending")
        result=await self.hass.async_add_executor_job(self.client.change_port_forward,action,rule,self._expected_routed())
        await self.async_request_refresh()
        return result

    @log_operation("dmz")
    async def async_change_dmz(self,data,confirmed):
        if self.entry.options.get(CONF_RESET_PENDING):raise KaonError("modem factory reset pending")
        if confirmed is not True:raise KaonError("DMZ confirmation required")
        result=await self.hass.async_add_executor_job(self.client.change_dmz,data,confirmed,self._expected_routed())
        await self.async_request_refresh()
        return result

    def _expected_routed(self):
        ident=(self.data or {}).get("routed_identity")
        expected=self.entry.unique_id
        if not self.last_update_success or not isinstance(ident,dict) or not isinstance(expected,str) or ident.get("serial")!=expected.lower() or not ident.get("cm_mac"):
            raise KaonError("Verified configured modem identity required")
        return dict(ident)
