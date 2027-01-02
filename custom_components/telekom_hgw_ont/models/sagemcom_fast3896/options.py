"""Config flow for the Sagemcom F@st 3896."""
from __future__ import annotations

import logging
from hmac import compare_digest
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import Fast3896Client, SagemcomAuthError, SagemcomConnectionError, SagemcomError, VERIFIED_CONTROL_FIRMWARE
from .tls_discovery import discover_fingerprint, normalize_fingerprint, FingerprintDiscoveryError
from .nat_control import NatError,valid_rule,valid_dmz,summarize
from .network_data import valid_local_host, router_mode, wifi_profile_valid
from .const import (
    CONF_EVENT_LOG,
    CONF_SCAN_INTERVAL,
    DEFAULT_EVENT_LOG,
    DEFAULT_HOST,
    DEFAULT_NAME,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

_PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _unique_id(info: dict[str, Any]) -> str | None:
    """Serial number, or the MAC address when the serial is not readable."""
    for key in ("SerialNumber", "MACAddress"):
        value = str(info.get(key) or "").strip()
        if value:
            return value.lower()
    return None


def _is_fast3896(info: Mapping[str, Any]) -> bool:
    model=str(info.get("ModelName") or "").strip().upper()
    number=str(info.get("ModelNumber") or "").strip().upper()
    return model=="FAST3896_MAGYAR" and number in ("","FAST3896") and _unique_id(info) is not None




class Fast3896OptionsFlow(OptionsFlow):
    """Polling, event log, and explicit admin Wi-Fi profile changes."""

    def __init__(self):
        self._selected_mapping=None
        self._new_mapping=None
        self._dmz=None
        self._edit=None

    def _coordinator(self):
        return getattr(self.config_entry,"runtime_data",None)

    def _data(self):
        c=self._coordinator()
        if c is None or not c.last_update_success:return {}
        if not router_mode((c.data or {}).get("network") or {}):return {}
        data=(c.data or {}).get("routed_controls") or {}
        serial=data.get("serial");expected=self.config_entry.unique_id
        if not isinstance(serial,str) or not isinstance(expected,str) or serial.lower()!=expected.lower():return {}
        return data

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        choices=["polling"]
        coordinator=self._coordinator()
        if coordinator is not None and coordinator.last_update_success and router_mode((coordinator.data or {}).get("network") or {}):
            if (coordinator.data or {}).get("software_version")==VERIFIED_CONTROL_FIRMWARE:
                choices.extend(["band_steering","factory_reset"])
                if (coordinator.data or {}).get("main_control_steering") is True:choices.append("shared_password")
                if (coordinator.data or {}).get("main_control_steering") is False:choices.extend(["wifi24_ssid","wifi24_security","wifi5_ssid","wifi5_security"])
        data=self._data()
        if data.get("port_forward_available"):choices.append("port_forward")
        if data.get("dmz_writable"):choices.append("dmz")
        if (data.get("guest_0") or {}).get("writable"):choices.append("guest24_ssid")
        if (data.get("guest_1") or {}).get("writable"):choices.append("guest5_ssid")
        return self.async_show_menu(step_id="init",menu_options=choices)

    async def async_step_shared_password(self,user_input=None):
        return await self._wifi_profile("shared","password",user_input)

    async def async_step_wifi24_ssid(self, user_input=None):
        return await self._wifi_profile("wifi24", "ssid", user_input)

    async def async_step_wifi24_password(self, user_input=None):
        return await self._wifi_profile("wifi24", "password", user_input)

    async def async_step_wifi5_ssid(self, user_input=None):
        return await self._wifi_profile("wifi5", "ssid", user_input)

    async def async_step_wifi5_password(self, user_input=None):
        return await self._wifi_profile("wifi5", "password", user_input)

    async def _wifi_profile(self, band, field, user_input):
        coordinator = getattr(self.config_entry, "runtime_data", None)
        network = (getattr(coordinator, "data", None) or {}).get("network") or {}
        if coordinator is None or not coordinator.last_update_success or not router_mode(network):
            return self.async_abort(reason="wifi_router_only")
        shared=band=="shared" and field=="password"
        if (field=="password" and not shared) or (coordinator.data or {}).get("software_version")!=VERIFIED_CONTROL_FIRMWARE or (coordinator.data or {}).get("main_control_steering") is not shared:
            return self.async_abort(reason="wifi_unavailable")
        errors = {}
        if user_input is not None:
            value = user_input.get("new_value")
            if user_input.get("confirm") is not True:
                errors["base"] = "wifi_confirm"
            elif not wifi_profile_valid("wifi24" if shared else band, field, value):
                errors["base"] = "wifi_invalid_value"
            else:
                try:
                    result = await coordinator.client.async_set_wifi_profile(band, field, value)
                except Exception:
                    result = "uncertain"
                # Do not keep or return submitted Wi-Fi credentials as options, state or errors.
                if result in ("applied", "unchanged", "password_acknowledged"):
                    if field == "ssid":
                        data = dict(coordinator.data or {})
                        net = dict(data.get("network") or {})
                        net[band + "_ssid"] = value
                        data["network"] = net
                        coordinator.async_set_updated_data(data)
                    return self.async_abort(reason="wifi_password_acknowledged" if field == "password" else "wifi_ssid_applied")
                if result == "uncertain":
                    return self.async_abort(reason="wifi_uncertain")
                if result == "bridge_mode":
                    return self.async_abort(reason="wifi_router_only")
                errors["base"] = {
                    "rejected": "wifi_rejected", "security_mode": "wifi_security_mode",
                    "invalid_value": "wifi_invalid_value", "not_connected": "wifi_unavailable",
                }.get(result, "wifi_unavailable")
        field_schema = _PASSWORD_SELECTOR if field == "password" else TextSelector()
        data_schema = vol.Schema({
            vol.Required("new_value"): field_schema,
            vol.Required("confirm", default=False): BooleanSelector(),
        })
        return self.async_show_form(
            step_id=band + "_" + field, data_schema=data_schema,
            errors=errors,
            description_placeholders={"current_ssid": str(network.get(("wifi24" if shared else band) + "_ssid") or "—")},
        )

    async def async_step_factory_reset(self, user_input=None):
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None or not coordinator.last_update_success or (coordinator.data or {}).get("software_version")!=VERIFIED_CONTROL_FIRMWARE or not router_mode((coordinator.data or {}).get("network") or {}):
            return self.async_abort(reason="factory_unavailable")
        errors = {}
        if user_input is not None:
            if user_input.get("confirm") is not True:
                errors["base"] = "factory_confirm"
            elif getattr(self, "_factory_attempted", False):
                return self.async_abort(reason="factory_uncertain")
            else:
                self._factory_attempted = True
                coordinator._factory_pending=True
                try:
                    result = await coordinator.client.async_factory_reset(True)
                except Exception:
                    result = "uncertain"
                if result in ("acknowledged","uncertain"):
                    options=dict(self.config_entry.options)
                    options["factory_reset_pending"]=True
                    self.hass.config_entries.async_update_entry(self.config_entry,options=options)
                else:
                    coordinator._factory_pending=False
                reason = {"acknowledged": "factory_acknowledged", "unsupported": "factory_unsupported",
                          "unavailable": "factory_unavailable"}.get(result, "factory_uncertain")
                return self.async_abort(reason=reason)
        return self.async_show_form(step_id="factory_reset",
            data_schema=vol.Schema({vol.Required("confirm", default=False): BooleanSelector()}), errors=errors)

    async def async_step_wifi24_security(self, user_input=None):
        return await self._wifi_advanced("wifi24", "security", user_input)

    async def async_step_wifi5_security(self, user_input=None):
        return await self._wifi_advanced("wifi5", "security", user_input)

    async def async_step_band_steering(self, user_input=None):
        return await self._wifi_advanced("wifi24", "steering", user_input)

    async def _wifi_advanced(self, band, field, user_input):
        coordinator = getattr(self.config_entry, "runtime_data", None)
        network = (getattr(coordinator, "data", None) or {}).get("network") or {}
        if coordinator is None or not coordinator.last_update_success or not router_mode(network):
            return self.async_abort(reason="wifi_router_only")
        try:
            caps = await coordinator.client.async_wifi_capabilities()
        except Exception:
            caps = {}
        if not caps.get("router"):
            return self.async_abort(reason="wifi_advanced_unavailable")
        if field == "security":
            options = caps.get(band + "_modes") or []
            current = caps.get(band + "_security")
            if not options or not isinstance(current, str):
                return self.async_abort(reason="wifi_advanced_unavailable")
            schema = vol.In(options)
        else:
            current = caps.get("steering")
            if type(current) is not bool:
                return self.async_abort(reason="wifi_advanced_unavailable")
            schema = BooleanSelector()
        errors = {}
        if user_input is not None:
            if user_input.get("confirm") is not True:
                errors["base"] = "wifi_confirm"
            elif getattr(self, "_advanced_attempted", False):
                return self.async_abort(reason="wifi_uncertain")
            else:
                self._advanced_attempted = True
                try:
                    result = await coordinator.client.async_set_wifi_advanced(band, field, user_input.get("new_value"), True)
                except Exception:
                    result = "uncertain"
                if result in ("applied", "unchanged"):
                    return self.async_abort(reason="wifi_advanced_applied")
                if result == "bridge_mode":
                    return self.async_abort(reason="wifi_router_only")
                return self.async_abort(reason="wifi_uncertain" if result == "uncertain" else "wifi_advanced_unavailable")
        return self.async_show_form(
            step_id="band_steering" if field == "steering" else band + "_security",
            data_schema=vol.Schema({vol.Required("new_value", default=current if field == "steering" or current in options else options[0]): schema, vol.Required("confirm", default=False): BooleanSelector()}),
            errors=errors,
        )

    async def async_step_polling(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_EVENT_LOG: bool(user_input[CONF_EVENT_LOG]),
                }
            )

        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=30,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_EVENT_LOG, default=opts.get(CONF_EVENT_LOG, DEFAULT_EVENT_LOG)
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="polling", data_schema=schema)

    async def async_step_port_forward(self,user_input=None) -> ConfigFlowResult:
        data=self._data()
        if data.get("port_forward_available") is not True:
            return self.async_abort(reason="nat_unavailable")
        choices=["port_forward_list"]
        if data.get("port_forward_writable") is True:
            choices += ["port_forward_add","port_forward_delete","port_forward_edit"]
        return self.async_show_menu(step_id="port_forward",menu_options=choices)

    async def async_step_port_forward_list(self,user_input=None) -> ConfigFlowResult:
        data=self._data()
        if data.get("port_forward_available") is not True:return self.async_abort(reason="nat_unavailable")
        if user_input is not None:return await self.async_step_port_forward()
        rows=data.get("port_forward_rules") or []
        lines="\n".join(summarize(row) for row in rows) or "—"
        return self.async_show_form(step_id="port_forward_list",data_schema=vol.Schema({}),
                                    description_placeholders={"rules":lines[:6000]})

    async def async_step_port_forward_add(self,user_input=None) -> ConfigFlowResult:
        data=self._data()
        if data.get("port_forward_writable") is not True:return self.async_abort(reason="nat_unavailable")
        errors={}
        if user_input is not None:
            try:
                self._new_mapping=valid_rule(user_input,data.get("lan_ipv4"),data.get("lan_mask"))

            except NatError:errors["base"]="nat_invalid"
            else:return await self.async_step_port_forward_confirm()
        return self.async_show_form(step_id="port_forward_add",data_schema=vol.Schema({
            vol.Required("description"):str,
            vol.Required("protocol"):vol.In(["TCP","UDP"]),
            vol.Required("external_port"):vol.All(vol.Coerce(int),vol.Range(min=1,max=65535)),
            vol.Required("internal_client"):str,
            vol.Required("internal_port"):vol.All(vol.Coerce(int),vol.Range(min=1,max=65535)),
        }),errors=errors)

    async def async_step_port_forward_confirm(self,user_input=None) -> ConfigFlowResult:
        data=self._data();rule=self._new_mapping;errors={}
        if data.get("port_forward_writable") is not True or not rule:return self.async_abort(reason="nat_unavailable")
        if user_input is not None:
            if user_input.get("ack") is not True:errors["base"]="confirm_required"
            else:
                c=self._coordinator()
                if c is None:return self.async_abort(reason="nat_unavailable")
                result=await c.async_routed_control("nat_add",rule,True)
                if result not in ("applied","unchanged"):return self.async_abort(reason="nat_uncertain" if result=="uncertain" else "nat_unavailable")
                return self.async_abort(reason="nat_success")
        return self.async_show_form(step_id="port_forward_confirm",data_schema=vol.Schema({
            vol.Required("ack",default=False):bool,
        }),errors=errors,description_placeholders={"rule":summarize(rule)})

    async def async_step_port_forward_delete(self,user_input=None) -> ConfigFlowResult:
        data=self._data()
        if data.get("port_forward_writable") is not True:return self.async_abort(reason="nat_unavailable")
        rows=data.get("port_forward_rules") or []
        choices={row["id"]:summarize(row) for row in rows if isinstance(row,dict) and row.get("id") and row.get("origin")=="Static"}
        if not choices:return self.async_abort(reason="nat_none")
        if user_input is not None:
            selected=user_input.get("rule")
            self._selected_mapping=next((dict(row) for row in rows if row.get("id")==selected),None)
            if self._selected_mapping is None:return self.async_abort(reason="nat_unavailable")
            return await self.async_step_port_forward_delete_confirm()
        return self.async_show_form(step_id="port_forward_delete",data_schema=vol.Schema({vol.Required("rule"):vol.In(choices)}))

    async def async_step_port_forward_delete_confirm(self,user_input=None) -> ConfigFlowResult:
        data=self._data();rule=self._selected_mapping;errors={}
        if data.get("port_forward_writable") is not True or not rule:return self.async_abort(reason="nat_unavailable")
        if user_input is not None:
            if user_input.get("ack") is not True:errors["base"]="confirm_required"
            else:
                c=self._coordinator()
                if c is None:return self.async_abort(reason="nat_unavailable")
                result=await c.async_routed_control("nat_delete",rule,True)
                if result not in ("applied","unchanged"):return self.async_abort(reason="nat_uncertain" if result=="uncertain" else "nat_unavailable")
                return self.async_abort(reason="nat_success")
        return self.async_show_form(step_id="port_forward_delete_confirm",data_schema=vol.Schema({
            vol.Required("ack",default=False):bool,
        }),errors=errors,description_placeholders={"rule":summarize(rule)})

    async def async_step_dmz(self,user_input=None) -> ConfigFlowResult:
        data=self._data();errors={}
        if data.get("dmz_writable") is not True:return self.async_abort(reason="dmz_unavailable")
        if user_input is not None:
            try:self._dmz=valid_dmz({"destination":"",**user_input},data.get("lan_ipv4"),data.get("lan_mask"))
            except NatError:errors["base"]="dmz_invalid"
            else:return await self.async_step_dmz_confirm()
        return self.async_show_form(step_id="dmz",data_schema=vol.Schema({
            vol.Required("enabled",default=False):bool,
            vol.Optional("destination",default=""):str,
        }),errors=errors,description_placeholders={"current":"ON" if data.get("dmz_enabled") else "OFF","destination":str(data.get("dmz_destination") or "—")})

    async def async_step_dmz_confirm(self,user_input=None) -> ConfigFlowResult:
        data=self._data();wanted=self._dmz;errors={}
        if data.get("dmz_writable") is not True or not wanted:return self.async_abort(reason="dmz_unavailable")
        if user_input is not None:
            if user_input.get("ack") is not True:errors["base"]="confirm_required"
            else:
                c=self._coordinator()
                if c is None:return self.async_abort(reason="dmz_unavailable")
                result=await c.async_routed_control("dmz",wanted,True)
                if result not in ("applied","unchanged"):return self.async_abort(reason="dmz_uncertain" if result=="uncertain" else "dmz_unavailable")
                return self.async_abort(reason="dmz_success")
        return self.async_show_form(step_id="dmz_confirm",data_schema=vol.Schema({
            vol.Required("ack",default=False):bool,
        }),errors=errors,description_placeholders={"enabled":"ON" if wanted["enabled"] else "OFF","destination":wanted["destination"] or "—"})

    async def async_step_port_forward_edit(self,user_input=None):
        data=self._data()
        if data.get("port_forward_writable") is not True:return self.async_abort(reason="nat_unavailable")
        rows=[r for r in data.get("port_forward_rules") or [] if r.get("origin")=="Static"]
        choices={r["id"]:summarize(r) for r in rows}
        if not choices:return self.async_abort(reason="nat_none")
        if user_input is not None:
            self._selected_mapping=next((dict(r) for r in rows if r["id"]==user_input.get("rule")),None)
            if self._selected_mapping is None:return self.async_abort(reason="nat_unavailable")
            return await self.async_step_port_forward_edit_confirm()
        return self.async_show_form(step_id="port_forward_edit",data_schema=vol.Schema({vol.Required("rule"):vol.In(choices)}))

    async def async_step_port_forward_edit_confirm(self,user_input=None):
        row=self._selected_mapping;data=self._data();errors={}
        if not row or data.get("port_forward_writable") is not True:return self.async_abort(reason="nat_unavailable")
        if user_input is not None:
            if user_input.get("ack") is not True:errors["base"]="confirm_required"
            elif type(user_input.get("enabled")) is not bool or not isinstance(user_input.get("description"),str) or not 1<=len(user_input["description"])<=64 or any(ord(c)<32 or ord(c)==127 for c in user_input["description"]):errors["base"]="nat_invalid"
            else:
                c=self._coordinator()
                if c is None:return self.async_abort(reason="nat_unavailable")
                result=await c.async_routed_control("nat_edit",{"rule":row,"description":user_input["description"],"enabled":user_input["enabled"]},True)
                if result not in ("applied","unchanged"):return self.async_abort(reason="nat_uncertain" if result=="uncertain" else "nat_unavailable")
                return self.async_abort(reason="nat_success")
        return self.async_show_form(step_id="port_forward_edit_confirm",data_schema=vol.Schema({vol.Required("description",default=row.get("description") or ""):str,
            vol.Required("enabled",default=row.get("enabled") is True):bool,vol.Required("ack",default=False):bool}),errors=errors,description_placeholders={"rule":summarize(row)})


    async def async_step_guest24_ssid(self,user_input=None):
        return await self._guest_ssid(0,"guest24_ssid",user_input)

    async def async_step_guest5_ssid(self,user_input=None):
        return await self._guest_ssid(1,"guest5_ssid",user_input)

    async def _guest_ssid(self,band,step,user_input):
        data=self._data();guest=data.get("guest_"+str(band)) or {}
        if not guest.get("writable"):return self.async_abort(reason="guest_unavailable")
        errors={}
        if user_input is not None:
            value=user_input.get("new_value")
            if user_input.get("confirm") is not True:errors["base"]="wifi_confirm"
            elif not isinstance(value,str) or not value.strip() or len(value.encode("utf-8"))>32 or any(ord(c)<32 or ord(c)==127 for c in value):errors["base"]="wifi_invalid_value"
            else:
                c=self._coordinator()
                if c is None:return self.async_abort(reason="guest_unavailable")
                result=await c.async_routed_control("guest_ssid",{"band":band,"value":value},True)
                if result in ("applied","unchanged"):return self.async_abort(reason="wifi_ssid_applied")
                return self.async_abort(reason="wifi_uncertain" if result=="uncertain" else "guest_unavailable")
        return self.async_show_form(step_id=step,data_schema=vol.Schema({vol.Required("new_value",default=guest.get("ssid") or ""):TextSelector(),
            vol.Required("confirm",default=False):BooleanSelector()}),errors=errors,description_placeholders={"current_ssid":guest.get("ssid") or "—"})
