"""Configuration flow with explicit certificate approval."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import MAIN_VERIFIED, MAINTENANCE, FGA2235Client, AuthenticationError, OntError, MutationUncertain, FormUnavailable, discover_fingerprint, private_ipv4
from .const import DOMAIN, DEFAULT_HOST, DEFAULT_USERNAME, CONF_FINGERPRINT, CONF_SERIAL, CONF_MAC, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, CONF_RESET_PENDING

class OntConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self._data = {}
        self._fingerprint = ""

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            if not private_ipv4(host) or not username or not password:
                errors["base"] = "invalid_input"
            else:
                try:
                    self._fingerprint = await self.hass.async_add_executor_job(discover_fingerprint, host)
                    second = await self.hass.async_add_executor_job(discover_fingerprint, host)
                    if second != self._fingerprint:
                        self._fingerprint=""
                        return self.async_show_form(step_id="user",data_schema=vol.Schema({
                            vol.Required(CONF_HOST,default=host):str,
                            vol.Required(CONF_USERNAME,default=username):str,
                            vol.Required(CONF_PASSWORD):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                        }),errors={"base":"certificate_changed"})
                except OntError:
                    errors["base"] = "cannot_connect"
                else:
                    self._data = {CONF_HOST: host, CONF_USERNAME: username, CONF_PASSWORD: password,
                                  CONF_FINGERPRINT: self._fingerprint}
                    return await self.async_step_certificate({"approve":True})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, DEFAULT_HOST)): str,
            vol.Required(CONF_USERNAME, default=(user_input or {}).get(CONF_USERNAME, DEFAULT_USERNAME)): str,
            vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }), errors=errors)

    async def async_step_certificate(self, user_input=None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if not user_input["approve"]:
                self._data.clear()
                self._fingerprint = ""
                return await self.async_step_user()
            data = self._data
            client = FGA2235Client(data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], self._fingerprint)
            try:
                info = await self.hass.async_add_executor_job(client.poll)
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except OntError:
                errors["base"] = "cannot_connect"
            else:
                identifier = info.get("serial")
                if not identifier or not info.get("mac"):return self.async_abort(reason="cannot_connect")
                data={**data,CONF_SERIAL:identifier,CONF_MAC:info["mac"]}
                await self.async_set_unique_id(str(identifier).lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Vantiva FGA2235 (" + data[CONF_HOST] + ")", data=data)
            self._data.clear()
            self._fingerprint = ""
            # Display a safe localized error without keeping credentials in the flow.
            return self.async_abort(reason=errors["base"])
        return self.async_show_form(
            step_id="certificate",
            data_schema=vol.Schema({vol.Required("approve", default=False): bool}),
            description_placeholders={"fingerprint": self._fingerprint},
            errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return OntOptionsFlow()

class OntOptionsFlow(OptionsFlow):
    """Configuration actions never save Wi-Fi passwords into HA entry options."""
    def __init__(self):
        self._band=0
        self._guest=False
        self._field=""
        self._reconnect_data={}
        self._reconnect_fingerprint=""

    def _coordinator(self):
        return getattr(self.config_entry,"runtime_data",None)

    def _data(self):
        c=self._coordinator()
        if c is None or not c.last_update_success or self.config_entry.options.get(CONF_RESET_PENDING):
            return {}
        return c.data or {}

    async def async_step_init(self,user_input=None) -> ConfigFlowResult:
        choices=["interval","reconnect"]
        if not self.config_entry.options.get(CONF_RESET_PENDING):
            data=self._data()
            for k in ("wifi_24","wifi_5"):
                if data.get(k+"_profile_writable") or data.get(k+"_steering_writable"):choices.append(k)
            if "system_reboot" in MAINTENANCE:choices.append("reboot")
            if "system_reset" in MAINTENANCE:choices.append("factory_reset")
            data=self._data()
            for k in ("guest_24","guest_5"):
                if data.get(k+"_profile_writable"):choices.append(k)
        return self.async_show_menu(step_id="init",menu_options=choices)

    async def async_step_interval(self,user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            options=dict(self.config_entry.options)
            options.update(user_input)
            return self.async_create_entry(title="",data=options)
        return self.async_show_form(step_id="interval",data_schema=vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL,default=self.config_entry.options.get(CONF_SCAN_INTERVAL,DEFAULT_SCAN_INTERVAL)):
                vol.All(vol.Coerce(int),vol.Range(min=30,max=3600)),
        }))

    async def async_step_reconnect(self,user_input=None) -> ConfigFlowResult:
        """Explicit reconfiguration after a factory reset or credential change."""
        errors={}
        if user_input is not None:
            host=user_input[CONF_HOST].strip()
            username=user_input[CONF_USERNAME].strip()
            password=user_input[CONF_PASSWORD]
            if not private_ipv4(host) or not username or not password:
                errors["base"]="invalid_input"
            else:
                duplicates=[e for e in self.hass.config_entries.async_entries(DOMAIN)
                            if e.entry_id!=self.config_entry.entry_id and e.data.get(CONF_HOST)==host]
                if duplicates:
                    return self.async_abort(reason="reconnect_duplicate")
                try:
                    self._reconnect_fingerprint=await self.hass.async_add_executor_job(discover_fingerprint,host)
                except OntError:
                    errors["base"]="cannot_connect"
                else:
                    self._reconnect_data={CONF_HOST:host,CONF_USERNAME:username,CONF_PASSWORD:password,
                                          CONF_FINGERPRINT:self._reconnect_fingerprint}
                    if self.config_entry.data.get(CONF_FINGERPRINT) == self._reconnect_fingerprint:
                        return await self.async_step_reconnect_certificate({"approve":True})
                    return await self.async_step_reconnect_certificate()
        return self.async_show_form(step_id="reconnect",data_schema=vol.Schema({
            vol.Required(CONF_HOST,default=(user_input or {}).get(CONF_HOST,self.config_entry.data[CONF_HOST])):str,
            vol.Required(CONF_USERNAME,default=(user_input or {}).get(CONF_USERNAME,self.config_entry.data[CONF_USERNAME])):str,
            vol.Required(CONF_PASSWORD):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }),errors=errors)

    async def async_step_reconnect_certificate(self,user_input=None) -> ConfigFlowResult:
        errors={}
        if user_input is not None:
            if user_input.get("approve") is not True:
                errors["base"]="confirm_required"
            elif not self._reconnect_data:
                return self.async_abort(reason="reconnect_failed")
            else:
                data=self._reconnect_data
                try:
                    client=FGA2235Client(data[CONF_HOST],data[CONF_USERNAME],data[CONF_PASSWORD],data[CONF_FINGERPRINT],self.config_entry.data.get(CONF_SERIAL),self.config_entry.data.get(CONF_MAC))
                    await self.hass.async_add_executor_job(client.poll)
                except AuthenticationError:
                    return self.async_abort(reason="reconnect_invalid_auth")
                except OntError:
                    return self.async_abort(reason="reconnect_failed")
                else:
                    # Do not enable polling before the explicitly supplied
                    # credentials and approved pin successfully authenticate.
                    options=dict(self.config_entry.options)
                    options.pop(CONF_RESET_PENDING,None)
                    merged={**self.config_entry.data,**data}
                    self.hass.config_entries.async_update_entry(self.config_entry,data=merged,options=options)
                    return self.async_abort(reason="reconnect_success")
                finally:
                    self._reconnect_data={}
                    self._reconnect_fingerprint=""
        return self.async_show_form(step_id="reconnect_certificate",data_schema=vol.Schema({
            vol.Required("approve",default=False):bool,
        }),errors=errors,description_placeholders={"fingerprint":self._reconnect_fingerprint})

    def _prefix(self):
        return ("guest_24" if self._band==0 else "guest_5") if self._guest else ("wifi_24" if self._band==0 else "wifi_5")

    async def async_step_wifi_24(self,user_input=None) -> ConfigFlowResult:
        self._band=0
        self._guest=False
        return await self._choose_wifi("wifi_24",user_input)

    async def async_step_wifi_5(self,user_input=None) -> ConfigFlowResult:
        self._band=1
        self._guest=False
        return await self._choose_wifi("wifi_5",user_input)

    async def async_step_guest_24(self,user_input=None):
        self._band=0
        self._guest=True
        return await self._choose_wifi("guest_24",user_input)

    async def async_step_guest_5(self,user_input=None):
        self._band=1
        self._guest=True
        return await self._choose_wifi("guest_5",user_input)

    async def async_step_guest_change(self,user_input=None):
        if not self._guest:return self.async_abort(reason="wifi_unavailable")
        return await self.async_step_wifi_change(user_input)

    async def _choose_wifi(self,step,user_input):
        data=self._data()
        prefix=self._prefix()
        choices={}
        if data.get(prefix+"_profile_writable") is True:
            if data.get(prefix+"_ssid_writable"):choices["ssid"]="Hálózatnév"
            if data.get(prefix+"_password_writable"):choices["password"]="Új Wi-Fi jelszó"
            if data.get(prefix+"_security_options"):
                choices["security"]="Titkosítás"
        if not self._guest and self._band==0 and data.get(prefix+"_steering_writable") is True:
            choices["steering"]="Band Steering"
        if not choices:
            return self.async_abort(reason="wifi_unavailable")
        if user_input is not None:
            if user_input.get("setting") not in choices:
                return self.async_abort(reason="wifi_unavailable")
            self._field=user_input["setting"]
            return await self.async_step_wifi_change()
        return self.async_show_form(step_id=step,data_schema=vol.Schema({
            vol.Required("setting"):vol.In(choices),
        }))

    async def async_step_wifi_change(self,user_input=None) -> ConfigFlowResult:
        data=self._data()
        prefix=self._prefix()
        errors={}
        field=self._field
        if field in ("ssid","password","security") and data.get(prefix+"_profile_writable") is not True:
            return self.async_abort(reason="wifi_unavailable")
        if field=="steering" and (self._band!=0 or data.get(prefix+"_steering_writable") is not True):
            return self.async_abort(reason="wifi_unavailable")
        if field=="ssid":
            if not data.get(prefix+"_ssid_writable"):return self.async_abort(reason="wifi_unavailable")
            value_key=vol.Required("value",default=data.get(prefix+"_ssid") or "")
            validator=str
        elif field=="password":
            if not data.get(prefix+"_password_writable"):return self.async_abort(reason="wifi_unavailable")
            value_key=vol.Required("value")
            validator=TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
        elif field=="security":
            options=data.get(prefix+"_security_options") or []
            if not options:
                return self.async_abort(reason="wifi_unavailable")
            value_key=vol.Required("value",default=data.get(prefix+"_security_value") if data.get(prefix+"_security_value") in options else options[0])
            validator=vol.In(options)
        elif field=="steering":
            value_key=vol.Required("value",default=data.get(prefix+"_steering_enabled") is True)
            validator=bool
        else:
            return self.async_abort(reason="wifi_unavailable")
        if user_input is not None:
            if user_input.get("ack") is not True:
                errors["base"]="confirm_required"
            else:
                coordinator=self._coordinator()
                if coordinator is None:
                    return self.async_abort(reason="wifi_unavailable")
                try:
                    await coordinator.async_change_wifi(self._band,("guest_" if self._guest else "")+field,user_input["value"])
                except MutationUncertain:
                    return self.async_abort(reason="wifi_uncertain")
                except OntError:
                    return self.async_abort(reason="wifi_unavailable")
                return self.async_create_entry(title="",data=dict(self.config_entry.options))
        return self.async_show_form(step_id="guest_change" if self._guest else "wifi_change",data_schema=vol.Schema({
            value_key:validator,vol.Required("ack",default=False):bool,
        }),errors=errors,description_placeholders={
            "band":"2,4 GHz" if self._band==0 else "5 GHz",
            "setting":{"ssid":"Hálózatnév","password":"Új jelszó","security":"Titkosítás","steering":"Band Steering"}[field],
        })

    async def async_step_factory_reset(self,user_input=None) -> ConfigFlowResult:
        return await self._maintenance("system_reset","factory_reset",user_input)

    async def async_step_reboot(self,user_input=None) -> ConfigFlowResult:
        return await self._maintenance("system_reboot","reboot",user_input)

    async def _maintenance(self,action,step,user_input):
        if action not in MAINTENANCE:return self.async_abort(reason="wifi_unavailable")
        errors={}
        if self.config_entry.options.get(CONF_RESET_PENDING):
            return self.async_abort(reason="reset_pending")
        if user_input is not None:
            if user_input.get("ack") is not True:
                errors["base"]="confirm_required"
            else:
                c=self._coordinator()
                if c is None:
                    return self.async_abort(reason="maintenance_unavailable")
                try:
                    result=await c.async_system_action(action,True)
                except OntError:
                    return self.async_abort(reason="maintenance_unavailable")
                if action=="system_reset":
                    options=dict(self.config_entry.options)
                    options[CONF_RESET_PENDING]=True
                    # Protect future restarts from attempting old credentials.
                    self.hass.config_entries.async_update_entry(self.config_entry,options=options)
                return self.async_abort(reason=step+"_"+result)
        return self.async_show_form(step_id=step,data_schema=vol.Schema({
            vol.Required("ack",default=False):bool,
        }),errors=errors,description_placeholders={"host":self.config_entry.data[CONF_HOST]})
