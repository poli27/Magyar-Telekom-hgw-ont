"""Unified local config flow. Never try credentials against multiple protocols."""
from __future__ import annotations

import asyncio

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_USERNAME, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .registry import DOMAIN, MODELS, CONF_MODEL, SRP, HTTP, CABLE_KAON, OPTIONS, adapter, entry_model
from .probe import probe, private_ipv4, first_use_pin, discover_pin, ProbeError, PinChanged
from .discovery import discover
from .full_discovery import available_subnets, full_scan, ScanResult
from .reachability import check_host, CheckResult
from .support_log import classify, initial_failure, record
from .fault_report import FIELDS, save_contact, validate_contact, dismiss_contact
from .auth import authenticate, same_binding, entry_data, http_identity, InvalidAuth, WrongModel, WrongDevice, BindingError

AUTO = "auto"


def _credentials_schema(defaults=None, *, include_model=True, include_isolated=True):
    defaults=defaults or {}
    fields={
        vol.Required(CONF_HOST,default=defaults.get(CONF_HOST,"192.168.1.1")):str,
        vol.Required(CONF_USERNAME,default=defaults.get(CONF_USERNAME,"admin")):str,
        vol.Required(CONF_PASSWORD):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    }
    if include_model:
        fields[vol.Required(CONF_MODEL,default=defaults.get(CONF_MODEL,AUTO))]=vol.In({AUTO:"Automatic / Automatikus",**MODELS})
    if include_isolated:
        fields[vol.Required("isolated",default=False)]=bool
    return vol.Schema(fields)


def _values(data):
    host=data.get(CONF_HOST)
    user=data.get(CONF_USERNAME)
    password=data.get(CONF_PASSWORD)
    if not isinstance(host,str) or not private_ipv4(host.strip()) or not isinstance(user,str) or not user.strip() or not isinstance(password,str) or not password:
        raise BindingError("Invalid credentials or private host")
    return host.strip(),user.strip(),password


def _duplicates(hass,host,exclude=None):
    """Refuse concurrent polling by old model-specific or another unified entry."""
    # Defend against both legacy domain installations and another unified host.
    return any(e.entry_id!=exclude and e.domain in (DOMAIN,*MODELS) and e.data.get(CONF_HOST)==host
               for e in hass.config_entries.async_entries())


async def _validated_trust(hass,model,host,pin=None,observed=None):
    if model in HTTP:
        return await hass.async_add_executor_job(http_identity,model,host)
    if pin:
        first=await hass.async_add_executor_job(discover_pin,host)
        if first!=pin:
            raise PinChanged("Configured TLS certificate changed")
        return first
    return await hass.async_add_executor_job(first_use_pin,host,observed)


def _error(err):
    if isinstance(err, PinChanged):return "certificate_changed"
    if isinstance(err, InvalidAuth):return "invalid_auth"
    if isinstance(err, WrongModel):return "wrong_model"
    if isinstance(err, WrongDevice):return "wrong_device"
    return {"timeout":"connection_timeout","refused":"connection_refused","unreachable":"connection_unreachable","tls":"tls_error","certificate_changed":"certificate_changed"}.get(classify(err),"cannot_connect")


class TelekomConfigFlow(ConfigFlow,domain=DOMAIN):
    VERSION=1

    def __init__(self):
        self._selected=None
        self._pending=None
        self._replace=None
        self._new_trust=None
        self._discovered={}
        self._discovery_host=None
        self._full_choices={}
        self._full_selected=None
        self._full_task=None
        self._full_result=None
        self._reachability_host=None
        self._reachability_result=None
        self._reachability_prompted=False
        self._support_stage="input"
        self._support_hint=None

    async def async_step_user(self,user_input=None) -> ConfigFlowResult:
        # Discovery never runs automatically on opening the config flow.
        if user_input is not None:
            return await self.async_step_manual(user_input)
        return self.async_show_menu(step_id="user",menu_options=["search","full_search","reachability","manual"])

    async def async_step_search(self,user_input=None):
        self._reachability_result=None
        self._discovery_host=None
        self._full_selected=None
        excluded={e.data.get(CONF_HOST) for e in self.hass.config_entries.async_entries()
                  if e.domain in (DOMAIN,*MODELS) and isinstance(e.data.get(CONF_HOST),str)}
        self._discovered=await discover(self.hass,excluded)
        if not self._discovered:
            initial_failure("discovery","no_match")
            return self.async_show_menu(step_id="discovery_empty",menu_options=["manual","search","full_search","reachability"])
        return await self.async_step_discovery_results()

    async def async_step_full_search(self,user_input=None):
        """A separate opt-in step; just opening it reads local adapter metadata."""
        if self._full_task is not None:
            return await self.async_step_full_scanning()
        self._full_result=None
        self._reachability_result=None
        self._discovery_host=None
        self._discovered={}
        self._full_selected=None
        errors={}
        if user_input is not None:
            selection=user_input.get("subnet")
            if selection=="manual":return await self.async_step_manual()
            if selection=="quick":return await self.async_step_search()
            candidate=self._full_choices.get(selection) if isinstance(selection,str) else None
            if candidate is None:
                errors["base"]="full_subnet_invalid"
            elif user_input.get("confirm_scan") is not True:
                errors["base"]="confirm_required"
            elif self._full_task is None:
                self._full_selected=candidate
                excluded={e.data.get(CONF_HOST) for e in self.hass.config_entries.async_entries()
                          if e.domain in (DOMAIN,*MODELS) and isinstance(e.data.get(CONF_HOST),str)}
                self._full_task=self.hass.async_create_task(
                    full_scan(self.hass,selection,excluded,progress=self.async_update_progress,expected=candidate))
                return await self.async_step_full_scanning()
        self._full_choices=await available_subnets(self.hass)
        if not self._full_choices:
            return self.async_show_menu(step_id="full_search_unavailable",menu_options=["manual","search","full_search","reachability"])
        choices={key:value.label for key,value in self._full_choices.items()}
        choices.update({"manual":"— Kézi IP / Manual IP —","quick":"— Gyors keresés / Quick search —"})
        return self.async_show_form(step_id="full_search",data_schema=vol.Schema({
            vol.Required("subnet",default=next(iter(self._full_choices))):vol.In(choices),
            vol.Required("confirm_scan",default=False):bool,
        }),errors=errors)

    async def async_step_full_scanning(self,user_input=None):
        task=self._full_task
        if task is None:
            if self._full_result is not None:
                return self.async_show_progress_done(next_step_id="full_results")
            return await self.async_step_full_search()
        if not task.done():
            return self.async_show_progress(step_id="full_scanning",progress_action="full_scanning",progress_task=task)
        try:
            self._full_result=task.result()
        except (Exception,asyncio.CancelledError):
            self._full_result=ScanResult({},status="unavailable")
        self._full_task=None
        self._discovered=self._full_result.matches
        return self.async_show_progress_done(next_step_id="full_results")

    async def async_step_full_results(self,user_input=None):
        r=self._full_result
        if r is None:
            return await self.async_step_full_search()
        summary={"count":str(len(self._discovered)),"checked":str(r.checked),"total":str(r.total)}
        if not self._discovered:
            reason=("full_empty_timeout" if r.status=="timeout" else "full_search_unavailable" if r.status!="complete" else "full_empty")
            if r.status in ("complete","timeout"):
                initial_failure("discovery","no_match" if r.status=="complete" else "timeout")
            return self.async_show_menu(step_id=reason,menu_options=["manual","search","full_search","reachability"],description_placeholders=summary)
        errors={}
        if user_input is not None:
            host=user_input.get("discovery_host")
            if host=="manual":return await self.async_step_manual()
            if host=="quick":return await self.async_step_search()
            if host=="retry":return await self.async_step_full_search()
            if isinstance(host,str) and host in self._discovered:
                if _duplicates(self.hass,host):return self.async_abort(reason="already_configured")
                self._discovery_host=host
                return await self.async_step_discovery_credentials()
            errors["base"]="cannot_connect"
        choices={host:f"{MODELS[evidence.model] if evidence.model in MODELS else 'FGA2233 / FGA2235 (SRP)'} ({host})"
                 for host,evidence in self._discovered.items()}
        choices.update({"manual":"— Kézi IP / Manual IP —","quick":"— Gyors keresés / Quick search —","retry":"— Új keresés / Search again —"})
        return self.async_show_form(step_id="full_partial_results" if r.status=="timeout" else "full_results",
            data_schema=vol.Schema({vol.Required("discovery_host",default=next(iter(self._discovered))):vol.In(choices)}),
            description_placeholders=summary,errors=errors)

    async def async_step_full_partial_results(self,user_input=None):
        return await self.async_step_full_results(user_input)

    async def async_step_full_empty(self,user_input=None):
        return await self.async_step_full_results(user_input)

    async def async_step_full_empty_timeout(self,user_input=None):
        return await self.async_step_full_results(user_input)

    async def async_step_full_search_unavailable(self,user_input=None):
        return self.async_show_menu(step_id="full_search_unavailable",menu_options=["manual","search","full_search","reachability"])

    async def async_step_reachability(self,user_input=None):
        """One confirmed local host, with no credential fields or auto-search."""
        if self._full_task is not None:
            return await self.async_step_full_scanning()
        self._discovery_host=None
        self._discovered={}
        self._full_selected=None
        self._reachability_result=None
        errors={}
        defaults=self._reachability_host or "192.168.1.1"
        if user_input is not None and self._reachability_prompted:
            host=user_input.get(CONF_HOST)
            if not isinstance(host,str) or not private_ipv4(host.strip()):
                errors["base"]="private_address_required"
            elif user_input.get("confirm_probe") is not True:
                defaults=host.strip()
                errors["base"]="confirm_required"
            else:
                self._reachability_host=host.strip()
                self._reachability_prompted=False
                self._reachability_result=await check_host(self.hass,self._reachability_host)
                result=self._reachability_result
                if result.status=="found" and result.evidence is not None:
                    self._discovered={self._reachability_host:result.evidence}
                elif result.status in ("timeout","refused","unreachable","connection","tls","certificate_changed"):
                    initial_failure("public_probe",result.status)
                return await self.async_step_reachability_result()
        self._reachability_prompted=True
        return self.async_show_form(step_id="reachability",data_schema=vol.Schema({
            vol.Required(CONF_HOST,default=defaults):str,
            vol.Required("confirm_probe",default=False):bool,
        }),errors=errors)

    async def async_step_reachability_result(self,user_input=None):
        result=self._reachability_result
        host=self._reachability_host
        if result is None or not private_ipv4(host):
            return await self.async_step_reachability()
        status=result.status if result.status in ("found","responded","timeout","refused","unreachable",
                    "connection","tls","certificate_changed","conflict","invalid","busy","unknown") else "unknown"
        menu=["manual","search","full_search","reachability"]
        placeholders={"host":host,"code":result.code}
        if status=="found" and result.evidence is not None:
            model=result.evidence.model
            placeholders["model"]=MODELS.get(model,"FGA2233 / FGA2235 (SRP)")
            if not _duplicates(self.hass,host):
                menu.insert(0,"reachability_continue")
        return self.async_show_menu(step_id=f"reachability_{status}",menu_options=menu,
                                    description_placeholders=placeholders)

    async def async_step_reachability_continue(self,user_input=None):
        result=self._reachability_result
        host=self._reachability_host
        if (result is None or result.status!="found" or result.evidence is None
                or not private_ipv4(host) or self._discovered.get(host)!=result.evidence):
            return await self.async_step_reachability()
        if _duplicates(self.hass,host):return self.async_abort(reason="already_configured")
        self._discovery_host=host
        return await self.async_step_discovery_credentials()

    async_step_reachability_found=async_step_reachability_result
    async_step_reachability_responded=async_step_reachability_result
    async_step_reachability_timeout=async_step_reachability_result
    async_step_reachability_refused=async_step_reachability_result
    async_step_reachability_unreachable=async_step_reachability_result
    async_step_reachability_connection=async_step_reachability_result
    async_step_reachability_tls=async_step_reachability_result
    async_step_reachability_certificate_changed=async_step_reachability_result
    async_step_reachability_conflict=async_step_reachability_result
    async_step_reachability_invalid=async_step_reachability_result
    async_step_reachability_busy=async_step_reachability_result
    async_step_reachability_unknown=async_step_reachability_result

    async def async_step_discovery_results(self,user_input=None):
        if not self._discovered:
            return self.async_show_menu(step_id="discovery_empty",menu_options=["manual","search","full_search","reachability"])
        errors={}
        if user_input is not None:
            host=user_input.get("discovery_host")
            if host=="manual":
                return await self.async_step_manual()
            if host in self._discovered:
                if _duplicates(self.hass,host):return self.async_abort(reason="already_configured")
                self._discovery_host=host
                return await self.async_step_discovery_credentials()
            errors["base"]="cannot_connect"
        choices={host:f"{MODELS[evidence.model] if evidence.model in MODELS else 'FGA2233 / FGA2235 (SRP)'} ({host})"
                 for host,evidence in self._discovered.items()}
        choices["manual"]="— Kézi IP / Manual IP —"
        return self.async_show_form(step_id="discovery_results",
            data_schema=vol.Schema({vol.Required("discovery_host",default=next(iter(self._discovered))):vol.In(choices)}),
            description_placeholders={"count":str(len(self._discovered))},errors=errors)

    async def async_step_discovery_credentials(self,user_input=None):
        host=self._discovery_host
        previous=self._discovered.get(host)
        if previous is None:return self.async_abort(reason="cannot_connect")
        errors={}
        if user_input is not None:
            try:
                # The host is selected from discovery, never taken from the
                # password form. Re-run the credential-free model probe before
                # trusting that the same interface still answers.
                self._support_stage="input";self._support_hint=previous.model or ("srp" if previous.srp else None)
                host,user,password=_values({**user_input,CONF_HOST:host})
                if _duplicates(self.hass,host):return self.async_abort(reason="already_configured")
                self._support_stage="public_probe"
                if self._full_selected is not None:
                    fresh=await available_subnets(self.hass)
                    if fresh.get(str(self._full_selected.network))!=self._full_selected:
                        raise WrongModel("Selected local network changed")
                self._support_stage="public_probe"
                evidence=await self.hass.async_add_executor_job(probe,host)
                if (evidence.conflict or not (evidence.model or evidence.srp)
                        or evidence.model!=previous.model or evidence.srp!=previous.srp):
                    raise WrongModel("Discovered public identity changed")
                if previous.fingerprint and evidence.fingerprint!=previous.fingerprint:
                    raise PinChanged("Discovered certificate changed")
                self._initial=(host,user,password,evidence)
                self._selected=evidence.model or "srp"
                if self._selected in CABLE_KAON:return await self.async_step_isolated_modem()
                return await self._finish_initial()
            except AbortFlow:raise
            except (BindingError, ProbeError) as err:
                self._initial=None
                initial_failure(self._support_stage,classify(err) if self._support_stage!="input" else "invalid_input",self._support_hint)
                errors["base"]=_error(err)
            except Exception as err:
                self._initial=None
                initial_failure(self._support_stage,classify(err),self._support_hint)
                errors["base"]=_error(err)
        return self.async_show_form(step_id="discovery_credentials",
            data_schema=vol.Schema({
                vol.Required(CONF_USERNAME,default="admin"):str,
                vol.Required(CONF_PASSWORD):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }),description_placeholders={"host":host,"model":MODELS.get(previous.model,"FGA2233 / FGA2235 (SRP)")},errors=errors)

    async def async_step_manual(self,user_input=None) -> ConfigFlowResult:
        self._reachability_result=None
        self._full_selected=None
        errors={}
        defaults={}
        if user_input is not None:
            defaults={k:user_input[k] for k in (CONF_HOST,CONF_USERNAME) if k in user_input}
            try:
                self._support_stage="input";self._support_hint=None
                host,user,password=_values(user_input)
                if _duplicates(self.hass,host):
                    return self.async_abort(reason="already_configured")
                self._support_stage="public_probe"
                evidence=await self.hass.async_add_executor_job(probe,host)
                if evidence.conflict:
                    raise WrongModel("Conflicting public identity")
                model=evidence.model or ("srp" if evidence.srp else None)
                self._initial=(host,user,password,evidence)
                self._support_hint=model
                if model is None:
                    initial_failure("public_probe",evidence.failure or "no_match")
                    # No login attempt occurred. Only now request the printed model.
                    return await self.async_step_choose_model()
                self._selected=model
                if model in CABLE_KAON:return await self.async_step_isolated_modem()
                return await self._finish_initial()
            except AbortFlow:raise
            except (BindingError, ProbeError) as err:
                self._initial=None
                initial_failure(self._support_stage,classify(err) if self._support_stage!="input" else "invalid_input",self._support_hint)
                errors["base"]=_error(err)
            except Exception as err:
                self._initial=None
                initial_failure(self._support_stage,classify(err),self._support_hint)
                errors["base"]=_error(err)
        return self.async_show_form(step_id="manual",data_schema=_credentials_schema(defaults,include_model=False,include_isolated=False),errors=errors)

    async def async_step_choose_model(self,user_input=None):
        if not getattr(self,"_initial",None):return self.async_abort(reason="cannot_connect")
        if user_input is not None:
            model=user_input.get(CONF_MODEL)
            if model not in MODELS:return self.async_abort(reason="wrong_model")
            self._selected=model
            if model in CABLE_KAON:return await self.async_step_isolated_modem()
            return await self._finish_initial()
        return self.async_show_form(step_id="choose_model",data_schema=vol.Schema({vol.Required(CONF_MODEL):vol.In(MODELS)}))

    async def async_step_isolated_modem(self,user_input=None):
        if not getattr(self,"_initial",None) or self._selected not in CABLE_KAON:
            return self.async_abort(reason="cannot_connect")
        if user_input is not None and user_input.get("isolated") is True:
            return await self._finish_initial()
        return self.async_show_form(step_id="isolated_modem",data_schema=vol.Schema({vol.Required("isolated",default=False):bool}),
            errors={"base":"isolation_required"} if user_input is not None else {})

    async def _finish_initial(self):
        host,user,password,evidence=self._initial
        selected=self._selected
        self._support_hint=selected;self._support_stage="binding"
        self._initial=None
        self._selected=None
        try:
            if _duplicates(self.hass,host):return self.async_abort(reason="already_configured")
            if self._full_selected is not None:
                fresh=await available_subnets(self.hass)
                if fresh.get(str(self._full_selected.network))!=self._full_selected:
                    raise WrongModel("Selected local network changed")
            if evidence.model and evidence.model!=selected or evidence.srp and selected not in (*SRP,"srp"):
                raise WrongModel("Selected interface conflicts with public model")
            if selected=="kaon_cg3006" and user!="admin":raise InvalidAuth()
            self._support_stage="trust"
            trust=await _validated_trust(self.hass,selected,host,observed=evidence.fingerprint)
            self._support_stage="authentication"
            binding=await authenticate(self.hass,selected,host,user,password,trust)
            self._support_stage="binding"
            await self.async_set_unique_id(binding.identifier)
            self._abort_if_unique_id_configured()
            # Also block old per-model entries on a different IP when serial matches.
            if any(e.domain in MODELS and e.unique_id==binding.identifier for e in self.hass.config_entries.async_entries()):
                return self.async_abort(reason="already_configured")
            self._customer_pending=(binding.identifier,host,f"{MODELS[binding.model]} ({host})",entry_data(binding,host,user,password))
            return await self.async_step_customer_contact()
        except AbortFlow:raise
        except (BindingError,ProbeError) as err:
            initial_failure(self._support_stage,classify(err),self._support_hint)
            return self.async_abort(reason=_error(err))
        except Exception as err:
            initial_failure(self._support_stage,classify(err),self._support_hint)
            return self.async_abort(reason=_error(err))

    async def async_step_customer_contact(self,user_input=None):
        """Optional, after a single verified login; never store contact in entry data."""
        pending=getattr(self,"_customer_pending",None)
        if pending is None:return self.async_abort(reason="cannot_connect")
        identifier,host,title,data=pending
        errors={}
        if user_input is not None:
            if _duplicates(self.hass,host):return self.async_abort(reason="already_configured")
            self._abort_if_unique_id_configured()
            if user_input.get("save_customer_contact") is True:
                try:
                    contact=validate_contact({k:user_input.get(k,"") for k in FIELDS})
                except ValueError:
                    errors["base"]="invalid_customer_contact"
                else:
                    try:
                        await save_contact(self.hass,identifier,contact)
                    except Exception:
                        errors["base"]="customer_storage_failed"
            else:
                # A skip is local, non-PII metadata only. Storage failure must
                # never stop modem setup; the optional offer can be dismissed later.
                try:
                    await dismiss_contact(self.hass,identifier)
                except Exception:
                    pass
            if not errors:
                self._customer_pending=None
                return self.async_create_entry(title=title,data=data)
        return self.async_show_form(step_id="customer_contact",data_schema=vol.Schema({
            vol.Required("save_customer_contact",default=False):bool,
            **{vol.Optional(k,default=""):str for k in FIELDS},
        }),errors=errors)

    async def async_step_reauth(self,entry_data) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self,user_input=None) -> ConfigFlowResult:
        entry=self._get_reauth_entry()
        errors={}
        if user_input is not None:
            try:
                host,user,password=_values({**user_input,CONF_HOST:entry.data[CONF_HOST]})
                model=entry_model(entry)
                trust=await _validated_trust(self.hass,model,host,entry.data.get("fingerprint"))
                # An HTTP marker change is not silently accepted on reauth.
                if model in HTTP and trust!=entry.data.get("identity"):
                    raise PinChanged()
                binding=await authenticate(self.hass,model,host,user,password,trust)
                if not same_binding(binding,entry):raise WrongDevice()
                await self.async_set_unique_id(binding.identifier)
                self._abort_if_unique_id_mismatch()
                options=dict(entry.options);options.pop("factory_reset_pending",None)
                record(self.hass,entry,"reauth","success")
                return self._apply(entry,binding,host,user,password,options)
            except AbortFlow:raise
            except (BindingError,ProbeError) as err:
                record(self.hass,entry,"reauth",classify(err));errors["base"]=_error(err)
            except Exception as err:
                record(self.hass,entry,"reauth",classify(err));errors["base"]=_error(err)
        return self.async_show_form(step_id="reauth_confirm",data_schema=vol.Schema({
            vol.Required(CONF_USERNAME,default=entry.data[CONF_USERNAME]):str,
            vol.Required(CONF_PASSWORD):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }),errors=errors)

    async def async_step_reconfigure(self,user_input=None) -> ConfigFlowResult:
        entry=self._get_reconfigure_entry()
        return await self._reconfigure(entry,user_input)

    async def _reconfigure(self,entry,user_input):
        errors={}
        if user_input is not None:
            try:
                host,user,password=_values(user_input)
                model=entry_model(entry)
                if _duplicates(self.hass,host,entry.entry_id):
                    return self.async_abort(reason="already_configured")
                if model in CABLE_KAON and user_input.get("isolated") is not True:
                    errors["base"]="isolation_required"
                else:
                    trust=await _validated_trust(self.hass,model,host)
                    saved=entry.data.get("identity" if model in HTTP else "fingerprint")
                    if trust!=saved:
                        self._pending=(host,user,password)
                        self._replace=entry
                        self._new_trust=trust
                        return await self.async_step_replace_identity()
                    return await self._finish_reconfigure(entry,host,user,password,trust)
            except AbortFlow:raise
            except (BindingError,ProbeError) as err:
                record(self.hass,entry,"reconfigure",classify(err));errors["base"]=_error(err)
            except Exception as err:
                record(self.hass,entry,"reconfigure",classify(err));errors["base"]=_error(err)
        return self.async_show_form(step_id="reconfigure",data_schema=_credentials_schema(entry.data,include_model=False,include_isolated=entry_model(entry) in CABLE_KAON),errors=errors)

    async def async_step_replace_identity(self,user_input=None) -> ConfigFlowResult:
        if not self._pending or self._replace is None or not self._new_trust:
            return self.async_abort(reason="cannot_connect")
        errors={}
        if user_input is not None:
            if user_input.get("approve") is not True:
                errors["base"]="confirm_required"
            else:
                host,user,password=self._pending
                entry=self._replace
                trust=self._new_trust
                self._pending=self._replace=self._new_trust=None
                try:
                    current=await _validated_trust(self.hass,entry_model(entry),host)
                    if current!=trust:raise PinChanged()
                    return await self._finish_reconfigure(entry,host,user,password,trust)
                except AbortFlow:raise
                except (ProbeError,BindingError) as err:
                    record(self.hass,entry,"reconfigure",classify(err));return self.async_abort(reason=_error(err))
                except Exception as err:
                    record(self.hass,entry,"reconfigure",classify(err));return self.async_abort(reason=_error(err))
        return self.async_show_form(step_id="replace_identity",data_schema=vol.Schema({vol.Required("approve",default=False):bool}),
            description_placeholders={"fingerprint":self._new_trust,"host":self._pending[0]},errors=errors)

    async def _finish_reconfigure(self,entry,host,user,password,trust):
        binding=await authenticate(self.hass,entry_model(entry),host,user,password,trust)
        if not same_binding(binding,entry):raise WrongDevice()
        await self.async_set_unique_id(binding.identifier)
        self._abort_if_unique_id_mismatch()
        options=dict(entry.options);options.pop("factory_reset_pending",None)
        record(self.hass,entry,"reconfigure","success")
        return self._apply(entry,binding,host,user,password,options)

    def _apply(self,entry,binding,host,user,password,options):
        data={**entry.data,**entry_data(binding,host,user,password)}
        if getattr(entry,"update_listeners",False):
            return self.async_update_and_abort(entry,data=data,options=options)
        return self.async_update_reload_and_abort(entry,data=data,options=options)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        model=entry_model(config_entry)
        cls=getattr(adapter(model,"options"),OPTIONS[model])
        return _namespaced_options(cls,model)()


def _namespaced_options(cls,model):
    """Dispatch existing, tested options steps without translation-key collisions."""
    prefix=model+"__"

    class ModelOptions(cls):
        async def async_step_init(self,user_input=None):
            if model=="sagemcom_fast3896" and self.config_entry.options.get("factory_reset_pending"):
                return self.async_show_menu(step_id="init",menu_options=["reconnect"])
            return await super().async_step_init(user_input)

        if model=="sagemcom_fast3896":
            async def _tracked_wifi(self,step,operation,user_input):
                result=await step(user_input)
                if model=="sagemcom_fast3896" and user_input and user_input.get("confirm") is True:
                    reason=result.get("reason","")
                    status={"wifi_advanced_applied":"success","wifi_password_acknowledged":"success",
                            "wifi_uncertain":"unconfirmed","wifi_router_only":"unavailable",
                            "wifi_advanced_unavailable":"unavailable","wifi_unavailable":"unavailable"}
                    code=status.get(reason.removeprefix(prefix),"invalid_input" if result.get("errors") else "unknown")
                    record(self.hass,self.config_entry,"wifi",code,operation)
                return result

            async def async_step_band_steering(self,user_input=None):
                return await self._tracked_wifi(super().async_step_band_steering,"band_steering",user_input)

            async def async_step_shared_password(self,user_input=None):
                return await self._tracked_wifi(super().async_step_shared_password,"wifi_shared_password",user_input)

        async def async_step_factory_reset(self,user_input=None):
            if user_input is not None and user_input.get("reset_word")!="RESET":
                result=await super().async_step_factory_reset(None)
                if result.get("data_schema") is not None:
                    result["errors"]={"reset_word":prefix+"reset_word_required"}
                return result
            return await super().async_step_factory_reset(user_input)

        def async_show_form(self, *, step_id, errors=None, **kwargs):
            if step_id=="factory_reset":
                fields=dict(kwargs["data_schema"].schema)
                fields[vol.Required("reset_word")]=str
                kwargs["data_schema"]=vol.Schema(fields)
            return super().async_show_form(step_id=prefix+step_id,
                errors={key:prefix+reason for key,reason in (errors or {}).items()},**kwargs)

        def async_show_menu(self, *, step_id, menu_options, **kwargs):
            choices={prefix+name:label for name,label in menu_options.items()} if isinstance(menu_options,dict) else [prefix+name for name in menu_options]
            return super().async_show_menu(step_id=prefix+step_id,menu_options=choices,**kwargs)

        def async_abort(self, *, reason, **kwargs):
            return super().async_abort(reason=prefix+reason,**kwargs)

        def __getattr__(self,name):
            expected="async_step_"+prefix
            if name.startswith(expected):
                return getattr(self,"async_step_"+name[len(expected):])
            raise AttributeError(name)

        # All reconnection paths must enforce the same saved physical identity.
        # Model-specific option flows retain their menu choices and form strings.
        async def async_step_reconnect(self,user_input=None):
            entry=self.config_entry
            if user_input is None:
                return self.async_show_form(step_id="reconnect",data_schema=_credentials_schema(entry.data,include_model=False,include_isolated=model in CABLE_KAON))
            try:
                host,user,password=_values(user_input)
                if _duplicates(self.hass,host,entry.entry_id):return self.async_abort(reason="reconnect_duplicate")
                if model in CABLE_KAON and user_input.get("isolated") is not True:
                    return self.async_show_form(step_id="reconnect",data_schema=_credentials_schema(entry.data,include_model=False),errors={"base":"isolation_required"})
                trust=await _validated_trust(self.hass,model,host)
                self._unified_reconnect=(host,user,password,trust)
                if trust==entry.data.get("identity" if model in HTTP else "fingerprint"):
                    return await self._commit_reconnect()
                return await self.async_step_reconnect_certificate()
            except Exception:
                return self.async_abort(reason="reconnect_failed")

        async def async_step_reconnect_certificate(self,user_input=None):
            pending=getattr(self,"_unified_reconnect",None)
            if pending is None:return self.async_abort(reason="reconnect_failed")
            if user_input is not None and user_input.get("approve") is True:
                try:
                    current=await _validated_trust(self.hass,model,pending[0])
                    if current!=pending[3]:raise PinChanged()
                    return await self._commit_reconnect()
                except Exception:
                    self._unified_reconnect=None
                    return self.async_abort(reason="reconnect_failed")
            step="reconnect_http_approval" if model in HTTP else "reconnect_certificate"
            return self.async_show_form(step_id=step,data_schema=vol.Schema({vol.Required("approve",default=False):bool}),
                description_placeholders={"identity":pending[3],"fingerprint":pending[3]},errors={"base":"confirm_required"} if user_input is not None else {})

        async def async_step_reconnect_http_approval(self,user_input=None):
            return await self.async_step_reconnect_certificate(user_input)

        async def _commit_reconnect(self):
            entry=self.config_entry
            host,user,password,trust=self._unified_reconnect
            self._unified_reconnect=None
            try:
                binding=await authenticate(self.hass,model,host,user,password,trust)
                if not same_binding(binding,entry):return self.async_abort(reason="reconnect_failed")
                options=dict(entry.options);options.pop("factory_reset_pending",None)
                self.hass.config_entries.async_update_entry(entry,data={**entry.data,**entry_data(binding,host,user,password)},options=options)
                if not getattr(entry,"update_listeners",False):self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(reason="reconnect_success")
            except InvalidAuth:return self.async_abort(reason="reconnect_invalid_auth")
            except Exception:return self.async_abort(reason="reconnect_failed")

    return ModelOptions
