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

from .api import Fast3896Client, SagemcomAuthError, SagemcomConnectionError, SagemcomError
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


class Fast3896ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the modem from the UI."""

    VERSION = 1

    async def _async_validate(
        self, host: str, username: str, password: str, fingerprint: str
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        if not valid_local_host(host):
            return None, {"base": "invalid_host"}
        fingerprint = normalize_fingerprint(fingerprint)
        if fingerprint is None:
            return None, {"base": "invalid_fingerprint"}
        client = Fast3896Client(
            aiohttp_client.async_get_clientsession(self.hass), host, username, password, fingerprint=fingerprint
        )
        try:
            info = await client.async_get_device_info()
        except SagemcomAuthError:
            return None, {"base": "invalid_auth"}
        except SagemcomConnectionError as err:
            if "certificate fingerprint changed" in str(err).lower():return None, {"base": "certificate_changed"}
            _LOGGER.warning("Sagemcom local transport error")
            return None, {"base": "cannot_connect"}
        except (SagemcomError, Exception):  # noqa: BLE001
            _LOGGER.warning("Unexpected reply from the modem at %s", host)
            return None, {"base": "unknown"}
        return info, {}

    def __init__(self) -> None:
        self._manual_data: dict[str, Any] = {}

    async def _read_peer_pin(self, host: str) -> str | None:
        """Retrieve peer certificate without sending login data."""
        if not valid_local_host(host):
            return None
        try:
            return await self.hass.async_add_executor_job(discover_fingerprint, host)
        except FingerprintDiscoveryError:
            return None

    @staticmethod
    def _credentials_schema(defaults: Mapping[str, Any], *, host: bool, manual: bool = False):
        fields = {}
        if host:
            fields[vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, DEFAULT_HOST))] = str
        fields[vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, DEFAULT_USERNAME))] = str
        fields[vol.Required(CONF_PASSWORD)] = _PASSWORD_SELECTOR
        if manual:
            fields[vol.Optional("fingerprint", default="")] = str
        return vol.Schema(fields)

    async def _create_validated(self, host: str, user_input: Mapping[str, Any], pin: str):
        info, errors = await self._async_validate(host, user_input[CONF_USERNAME], user_input[CONF_PASSWORD], pin)
        if info is None:
            return None, errors
        # The authenticated, TLS-pinned device must report the exact modem
        # identity rather than a generic web service or a different model.
        if not _is_fast3896(info):
            return None, {"base": "wrong_model"}
        await self.async_set_unique_id(_unique_id(info) or host)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        return self.async_create_entry(
            title=DEFAULT_NAME + " · Wi-Fi-beállítások (fogaskerék gomb) →",
            data={CONF_HOST:host, CONF_USERNAME:user_input[CONF_USERNAME],
                  CONF_PASSWORD:user_input[CONF_PASSWORD], "fingerprint": pin},
        ), {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Trust on first use: a user-selected private IPv4, then pin before login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input.get(CONF_HOST, "")).strip()
            if not valid_local_host(host):
                errors["base"] = "invalid_host"
            else:
                pin = await self._read_peer_pin(host)
                if pin is None:
                    # Do not keep a password while waiting for manual fallback.
                    self._manual_data = {CONF_HOST:host, CONF_USERNAME:user_input[CONF_USERNAME]}
                    return await self.async_step_manual_fingerprint()
                # Detect immediate changes between two independent TLS
                # handshakes. The existing pinned client checks every
                # connection again before transmitting HTTP/login data.
                observed = await self._read_peer_pin(host)
                if observed is None:
                    errors["base"] = "fingerprint_unavailable"
                elif not compare_digest(pin, observed):
                    errors["base"] = "certificate_changed"
                else:
                    result, errors = await self._create_validated(host,user_input,pin)
                    if result is not None:return result
        return self.async_show_form(
            step_id="user", data_schema=self._credentials_schema(user_input or {},host=True), errors=errors
        )

    async def async_step_manual_fingerprint(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Optional fallback when auto discovery failed, always use exact manual pin."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host=str(user_input.get(CONF_HOST,"")).strip()
            pin=normalize_fingerprint(user_input.get("fingerprint"))
            if not valid_local_host(host):
                errors["base"]="invalid_host"
            elif not pin:
                errors["base"]="invalid_fingerprint"
            else:
                observed=await self._read_peer_pin(host)
                if observed is not None and not compare_digest(observed,pin):
                    errors["base"]="fingerprint_mismatch"
                else:
                    result,errors=await self._create_validated(host,user_input,pin)
                    if result is not None:
                        self._manual_data={}
                        return result
        if user_input is None:
            errors["base"]="fingerprint_unavailable"
        return self.async_show_form(
            step_id="manual_fingerprint",data_schema=self._credentials_schema(user_input or self._manual_data,host=True,manual=True),errors=errors
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Reauthentication never silently adopts a new certificate."""
        entry = self._get_reauth_entry()
        errors={}
        host=entry.data[CONF_HOST]
        saved=normalize_fingerprint(entry.data.get("fingerprint"))
        if user_input is not None:
            if not saved:
                errors["base"]="certificate_changed"
            elif not valid_local_host(host):
                errors["base"]="invalid_host"
            else:
                observed=await self._read_peer_pin(host)
                if observed is None:errors["base"]="fingerprint_unavailable"
                elif not compare_digest(saved,observed):errors["base"]="certificate_changed"
                else:
                    info,errors=await self._async_validate(host,user_input[CONF_USERNAME],user_input[CONF_PASSWORD],saved)
                    if info is not None:
                        if not _is_fast3896(info):
                            errors["base"]="wrong_model"
                        else:
                            await self.async_set_unique_id(_unique_id(info) or host)
                            self._abort_if_unique_id_mismatch(reason="wrong_device")
                            return self.async_update_reload_and_abort(entry,data_updates={
                                CONF_USERNAME:user_input[CONF_USERNAME],CONF_PASSWORD:user_input[CONF_PASSWORD],"fingerprint":saved})
        return self.async_show_form(step_id="reauth_confirm",
            data_schema=self._credentials_schema(user_input or entry.data,host=False),errors=errors,
            description_placeholders={"host":host})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """An explicit manual verified pin is required to adopt another certificate."""
        entry=self._get_reconfigure_entry()
        errors={}
        if user_input is not None:
            host=str(user_input.get(CONF_HOST,"")).strip()
            override=str(user_input.get("fingerprint","")).strip()
            pin=normalize_fingerprint(override) if override else normalize_fingerprint(entry.data.get("fingerprint"))
            if not valid_local_host(host):
                errors["base"]="invalid_host"
            elif pin is None:
                errors["base"]="invalid_fingerprint" if override else "certificate_changed"
            else:
                observed=await self._read_peer_pin(host)
                if observed is None:errors["base"]="fingerprint_unavailable"
                elif not compare_digest(pin,observed):errors["base"]="fingerprint_mismatch" if override else "certificate_changed"
                else:
                    info,errors=await self._async_validate(host,user_input[CONF_USERNAME],user_input[CONF_PASSWORD],pin)
                    if info is not None:
                        if not _is_fast3896(info):errors["base"]="wrong_model"
                        else:
                            await self.async_set_unique_id(_unique_id(info) or host)
                            self._abort_if_unique_id_mismatch(reason="wrong_device")
                            return self.async_update_reload_and_abort(entry,data_updates={
                                CONF_HOST:host,CONF_USERNAME:user_input[CONF_USERNAME],CONF_PASSWORD:user_input[CONF_PASSWORD],"fingerprint":pin})
        return self.async_show_form(step_id="reconfigure",
            data_schema=self._credentials_schema(user_input or entry.data,host=True,manual=True),errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return Fast3896OptionsFlow()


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
        data=(c.data or {}).get("routed_controls") or {}
        serial=data.get("serial");expected=self.config_entry.unique_id
        if not isinstance(serial,str) or not isinstance(expected,str) or serial.lower()!=expected.lower():return {}
        return data

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        choices=["polling", "wifi24_ssid", "wifi24_password", "wifi24_security", "wifi5_ssid", "wifi5_password", "wifi5_security", "band_steering", "factory_reset"]
        data=self._data()
        if data.get("port_forward_available"):choices.append("port_forward")
        if data.get("dmz_writable"):choices.append("dmz")
        if (data.get("guest_0") or {}).get("writable"):choices.append("guest24_ssid")
        if (data.get("guest_1") or {}).get("writable"):choices.append("guest5_ssid")
        return self.async_show_menu(step_id="init",menu_options=choices)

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
        if coordinator is None or not coordinator.last_update_success or not router_mode(network.get("bridge_mode")):
            return self.async_abort(reason="wifi_router_only")
        errors = {}
        if user_input is not None:
            value = user_input.get("new_value")
            if user_input.get("confirm") is not True:
                errors["base"] = "wifi_confirm"
            elif not wifi_profile_valid(band, field, value):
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
            description_placeholders={"current_ssid": str(network.get(band + "_ssid") or "—")},
        )

    async def async_step_factory_reset(self, user_input=None):
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None or not coordinator.last_update_success:
            return self.async_abort(reason="factory_unavailable")
        errors = {}
        if user_input is not None:
            if user_input.get("confirm") is not True:
                errors["base"] = "factory_confirm"
            elif getattr(self, "_factory_attempted", False):
                return self.async_abort(reason="factory_uncertain")
            else:
                self._factory_attempted = True
                try:
                    result = await coordinator.client.async_factory_reset(True)
                except Exception:
                    result = "uncertain"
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
        if coordinator is None or not coordinator.last_update_success or not router_mode(network.get("bridge_mode")):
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
