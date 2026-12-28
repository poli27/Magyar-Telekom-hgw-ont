"""Configuration flow with explicit certificate approval."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import Sagem5655v2Client, AuthenticationError, Sagem5655v2Error, MutationUncertain, FormUnavailable, MAINTENANCE, discover_identity, private_ipv4
from .nat import NatError,valid_rule,valid_dmz,summarize
from .const import DOMAIN, DEFAULT_HOST, DEFAULT_USERNAME, CONF_IDENTITY, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, CONF_RESET_PENDING

class Sagem5655v2ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self._data = {}
        self._identity = ""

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
                    self._identity = await self.hass.async_add_executor_job(discover_identity, host)
                except Sagem5655v2Error:
                    errors["base"] = "cannot_connect"
                else:
                    self._data = {CONF_HOST: host, CONF_USERNAME: username, CONF_PASSWORD: password,
                                  CONF_IDENTITY: self._identity}
                    return await self.async_step_http_approval({"approve":True})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, DEFAULT_HOST)): str,
            vol.Required(CONF_USERNAME, default=(user_input or {}).get(CONF_USERNAME, DEFAULT_USERNAME)): str,
            vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }), errors=errors)

    async def async_step_http_approval(self, user_input=None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if not user_input["approve"]:
                self._data.clear()
                self._identity = ""
                return await self.async_step_user()
            data = self._data
            client = Sagem5655v2Client(data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], self._identity)
            try:
                info = await self.hass.async_add_executor_job(client.poll)
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except Sagem5655v2Error:
                errors["base"] = "cannot_connect"
            else:
                identifier = info["device_id"]
                data["device_mac"]=info["device_mac"]
                await self.async_set_unique_id(str(identifier).lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Sagemcom F@st 5655v2 (" + data[CONF_HOST] + ")", data=data)
            self._data.clear()
            self._identity = ""
            # Display a safe localized error without keeping credentials in the flow.
            return self.async_abort(reason=errors["base"])
        return self.async_show_form(
            step_id="http_approval",
            data_schema=vol.Schema({vol.Required("approve", default=False): bool}),
            description_placeholders={"identity": self._identity},
            errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Sagem5655v2OptionsFlow()

class Sagem5655v2OptionsFlow(OptionsFlow):
    """Configuration actions never save Wi-Fi passwords into HA entry options."""
    def __init__(self):
        self._band=0
        self._guest=False
        self._selected_mapping=None
        self._edit=None
        self._new_mapping=None
        self._dmz=None
        self._field=""
        self._reconnect_data={}
        self._reconnect_identity=""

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
            if data.get("wifi_24_profile_writable") or data.get("wifi_24_steering_writable"):choices.append("wifi_24")
            if data.get("wifi_5_profile_writable"):choices.append("wifi_5")
            if "system_reboot" in MAINTENANCE:choices.append("reboot")
            if "system_reset" in MAINTENANCE:choices.append("factory_reset")
            if data.get("wifi_24_guest_profile_writable"):choices.append("guest_24")
            if data.get("wifi_5_guest_profile_writable"):choices.append("guest_5")
            if data.get("port_forward_available"):choices.append("port_forward")
            if data.get("dmz_writable"):choices.append("dmz")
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
                    self._reconnect_identity=await self.hass.async_add_executor_job(discover_identity,host)
                except Sagem5655v2Error:
                    errors["base"]="cannot_connect"
                else:
                    self._reconnect_data={CONF_HOST:host,CONF_USERNAME:username,CONF_PASSWORD:password,
                                          CONF_IDENTITY:self._reconnect_identity}
                    return await self.async_step_reconnect_http_approval({"approve":True})
        return self.async_show_form(step_id="reconnect",data_schema=vol.Schema({
            vol.Required(CONF_HOST,default=(user_input or {}).get(CONF_HOST,self.config_entry.data[CONF_HOST])):str,
            vol.Required(CONF_USERNAME,default=(user_input or {}).get(CONF_USERNAME,self.config_entry.data[CONF_USERNAME])):str,
            vol.Required(CONF_PASSWORD):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }),errors=errors)

    async def async_step_reconnect_http_approval(self,user_input=None) -> ConfigFlowResult:
        errors={}
        if user_input is not None:
            if user_input.get("approve") is not True:
                errors["base"]="confirm_required"
            elif not self._reconnect_data:
                return self.async_abort(reason="reconnect_failed")
            else:
                data=self._reconnect_data
                try:
                    client=Sagem5655v2Client(data[CONF_HOST],data[CONF_USERNAME],data[CONF_PASSWORD],data[CONF_IDENTITY])
                    info = await self.hass.async_add_executor_job(client.poll)
                    if str(info["device_id"]).lower() != self.config_entry.unique_id or info.get("device_mac")!=self.config_entry.data.get("device_mac"):
                        return self.async_abort(reason="reconnect_failed")
                except AuthenticationError:
                    return self.async_abort(reason="reconnect_invalid_auth")
                except Sagem5655v2Error:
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
                    self._reconnect_identity=""
        return self.async_show_form(step_id="reconnect_http_approval",data_schema=vol.Schema({
            vol.Required("approve",default=False):bool,
        }),errors=errors,description_placeholders={"identity":self._reconnect_identity})

    def _prefix(self):
        return ("wifi_24" if self._band==0 else "wifi_5")+("_guest" if self._guest else "")

    async def async_step_wifi_24(self,user_input=None) -> ConfigFlowResult:
        self._band=0
        self._guest=False
        return await self._choose_wifi("wifi_24",user_input)

    async def async_step_wifi_5(self,user_input=None) -> ConfigFlowResult:
        self._band=1
        self._guest=False
        return await self._choose_wifi("wifi_5",user_input)

    async def async_step_guest_24(self,user_input=None) -> ConfigFlowResult:
        self._band=0
        self._guest=True
        return await self._choose_wifi("guest_24",user_input)

    async def async_step_guest_5(self,user_input=None) -> ConfigFlowResult:
        self._band=1
        self._guest=True
        return await self._choose_wifi("guest_5",user_input)

    async def _choose_wifi(self,step,user_input):
        data=self._data()
        prefix=self._prefix()
        choices={}
        if data.get(prefix+"_profile_writable") is True:
            choices["ssid"]="Hálózatnév"
            if data.get(prefix+"_password_writable") is True:choices["password"]="Új Wi-Fi jelszó"
            if data.get(prefix+"_security_options"):
                choices["security"]="Titkosítás"
        if not self._guest and self._band==0 and data.get(prefix+"_steering_writable") is True:
            choices["steering"]="Band Steering"
        if not choices:
            return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
        if user_input is not None:
            if user_input.get("setting") not in choices:
                return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
            self._field=user_input["setting"]
            return await self.async_step_wifi_change()
        return self.async_show_form(step_id=step,data_schema=vol.Schema({
            vol.Required("setting"):vol.In(choices),
        }))

    async def async_step_guest_change(self,user_input=None) -> ConfigFlowResult:
        if not self._guest:return self.async_abort(reason="guest_unavailable")
        return await self.async_step_wifi_change(user_input)

    async def async_step_wifi_change(self,user_input=None) -> ConfigFlowResult:
        data=self._data()
        prefix=self._prefix()
        errors={}
        field=self._field
        if field in ("ssid","password","security") and data.get(prefix+"_profile_writable") is not True:
            return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
        if field=="steering" and (self._band!=0 or data.get(prefix+"_steering_writable") is not True):
            return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
        if field=="ssid":
            value_key=vol.Required("value",default=data.get(prefix+"_ssid") or "")
            validator=str
        elif field=="password":
            if data.get(prefix+"_password_writable") is not True:return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
            value_key=vol.Required("value")
            validator=TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
        elif field=="security":
            options=data.get(prefix+"_security_options") or []
            if not options:
                return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
            value_key=vol.Required("value",default=data.get(prefix+"_security_value") if data.get(prefix+"_security_value") in options else options[0])
            validator=vol.In({v:{"WPA2_PERSONAL":"WPA2-Personal (ajánlott)","WPA_WPA2_PERSONAL":"WPA/WPA2-Personal (régi, gyengébb)"}.get(v,v) for v in options})
        elif field=="steering":
            value_key=vol.Required("value",default=data.get(prefix+"_steering_enabled") is True)
            validator=bool
        else:
            return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
        if user_input is not None:
            if user_input.get("ack") is not True:
                errors["base"]="confirm_required"
            else:
                coordinator=self._coordinator()
                if coordinator is None:
                    return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
                try:
                    await coordinator.async_change_wifi(self._band,("guest_" if self._guest else "")+field,user_input["value"])
                except MutationUncertain:
                    return self.async_abort(reason="wifi_uncertain")
                except Sagem5655v2Error:
                    return self.async_abort(reason="guest_unavailable" if self._guest else "wifi_unavailable")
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
        if action not in MAINTENANCE:return self.async_abort(reason="maintenance_unavailable")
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
                except Sagem5655v2Error:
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
                try:await c.async_change_port_forward("add",rule)
                except MutationUncertain:return self.async_abort(reason="nat_uncertain")
                except Sagem5655v2Error:return self.async_abort(reason="nat_unavailable")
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
                try:await c.async_change_port_forward("delete",rule)
                except MutationUncertain:return self.async_abort(reason="nat_uncertain")
                except Sagem5655v2Error:return self.async_abort(reason="nat_unavailable")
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
                try:await c.async_change_dmz(wanted,True)
                except MutationUncertain:return self.async_abort(reason="dmz_uncertain")
                except Sagem5655v2Error:return self.async_abort(reason="dmz_unavailable")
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
                try:await c.async_change_port_forward("edit",{"rule":row,"description":user_input["description"],"enabled":user_input["enabled"]})
                except MutationUncertain:return self.async_abort(reason="nat_uncertain")
                except Sagem5655v2Error:return self.async_abort(reason="nat_unavailable")
                return self.async_abort(reason="nat_success")
        return self.async_show_form(step_id="port_forward_edit_confirm",data_schema=vol.Schema({vol.Required("description",default=row.get("description") or ""):str,
            vol.Required("enabled",default=row.get("enabled") is True):bool,vol.Required("ack",default=False):bool}),errors=errors,description_placeholders={"rule":summarize(row)})


