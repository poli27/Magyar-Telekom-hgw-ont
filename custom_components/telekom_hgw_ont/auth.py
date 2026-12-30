"""Authenticated model binding, with exactly one chosen native protocol."""
from __future__ import annotations

from dataclasses import dataclass
from hmac import compare_digest
from importlib import import_module
import re

from .registry import adapter, MODELS, SRP, HTTP
from .probe import private_ipv4, first_use_pin, ProbeError
from .support_log import classify


class BindingError(Exception):
    """No entry is created from unverifiable identity."""


class InvalidAuth(BindingError):
    pass


class WrongModel(BindingError):
    pass


class WrongDevice(BindingError):
    pass


@dataclass(frozen=True)
class Binding:
    model: str
    identifier: str
    data: dict


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_:.\-]{4,80}", value) or not value.strip("0:-"):
        raise BindingError("Missing or invalid device identifier")
    return value.lower()


def _mac(value):
    if not isinstance(value,str):
        raise BindingError("Missing modem MAC")
    mac=value.replace(":","").replace("-","").lower()
    if not re.fullmatch(r"[0-9a-f]{12}",mac) or mac=="0"*12:
        raise BindingError("Invalid modem MAC")
    return mac


def _binding(model, identifier, **data):
    if model not in MODELS:
        raise WrongModel("Unsupported modem")
    return Binding(model,_identifier(identifier),data)


def _srp(host,user,password,pin,selected):
    """Both FGA models share one verified SRP exchange, then one system identity read."""
    api = adapter("technicolor_fga2233","api")
    parser = adapter("technicolor_fga2233","parser")
    client = api.FGA2233Client(host,user,password,pin)
    try:
        client.login()
        html=client._request("GET",api.SYSTEM)
        fields=parser._pairs(html,{"Manufacturer Name":"model","Serial Number":"serial","MAC Address":"mac","Product Name":"product","Product Vendor":"vendor"})
        models={"FGA2233":"technicolor_fga2233","FGA2235":"vantiva_fga2235"}
        model=models.get(fields.get("model"))
        if model is None or selected is not None and selected!=model:
            raise WrongModel("Unexpected authenticated modem model")
        serial=fields.get("serial")
        mac=_mac(fields.get("mac"))
        if model=="vantiva_fga2235":
            parsed=adapter(model,"parser").parse_system(html)
            if parsed.get("serial")!=serial or _mac(parsed.get("mac"))!=mac:
                raise WrongDevice("Inconsistent system identity")
            # This model was lab validated with matching GPON/system serial.
            gp=adapter(model,"parser").parse_gpon(client._request("GET","/modals/gpon-info-modal.lp"))
            if gp.get("gpon_serial")!=serial:
                raise WrongDevice("GPON serial mismatch")
        return _binding(model,serial,serial=serial,mac=mac.upper(),fingerprint=pin)
    except api.AuthenticationError:
        raise InvalidAuth("ONT rejected login") from None
    except (api.OntError,ValueError) as err:
        safe=BindingError("Native SRP interface unavailable");safe.support_reason=classify(err)
        raise safe from None
    finally:
        client.logout()


def _sync_bind(model, host, user, password, trust):
    if model in SRP or model=="srp":
        return _srp(host,user,password,trust,None if model=="srp" else model)
    api=adapter(model,"api")
    client=None
    try:
        if model=="kaon_cg3000":
            client=api.KaonClient(host,user,password,trust)
            client.login()
            result=adapter(model,"parser").parse_cm(client._request("GET",api.CM))
            if result.get("hardware_version")!="CG3000 REV: V1.2":
                raise WrongModel("Unexpected CG3000 hardware identity")
            return _binding(model,result.get("serial"),cm_mac=_mac(result.get("cm_mac")),fingerprint=trust)
        if model=="kaon_cg3006":
            client=api.KaonClient(host,user,password,trust)
            client._login()
            result=client._identity(require_ready=True)
            return _binding(model,result.get("device_id"),cm_mac=_mac(result.get("cm_mac")),cm_serial=result.get("serial"),fingerprint=trust)
        if model=="kaon_pg2380g":
            client=api.KaonClient(host,user,password,trust)
            client._login()
            result=client._identity()
            return _binding(model,result.get("device_id"),fingerprint=trust)
        if model=="kaon_pg2390g":
            client=api.KaonClient(host,user,password,trust)
            client._login()
            client._identify()
            return _binding(model,client.expected_id,fingerprint=trust)
        if model in HTTP:
            # Native HTTP marker is rechecked by the adapter itself before login.
            name="Sagem5655v2Client" if model=="sagemcom_fast5655v2" else "Sagem5670Client"
            client=getattr(api,name)(host,user,password,trust)
            client._login()
            result=client._check_model()
            extra={"device_mac":result["device_mac"]} if model=="sagemcom_fast5655v2" else {}
            return _binding(model,result.get("device_id"),identity=trust,**extra)
        raise WrongModel("Unsupported native protocol")
    except getattr(api,"AuthenticationError",BindingError):
        raise InvalidAuth("Modem rejected login") from None
    except BindingError:
        raise
    except Exception as err:
        # Preserve only a controlled reason; no native message or response.
        safe=BindingError("Native modem interface unavailable or identity mismatch");safe.support_reason=classify(err)
        raise safe from None
    finally:
        if client is not None:
            try:
                if model in HTTP:client._logout()
                else:client.close()
            except Exception:pass


async def authenticate(hass, model, host, username, password, trust):
    if model not in MODELS and model!="srp" or not private_ipv4(host) or not username or not password:
        raise BindingError("Invalid modem setup")
    if model=="sagemcom_fast3896":
        api=await hass.async_add_executor_job(adapter,model,"api")
        aiohttp_client=await hass.async_add_executor_job(import_module,"homeassistant.helpers.aiohttp_client")
        client=api.Fast3896Client(aiohttp_client.async_get_clientsession(hass),host,username,password,fingerprint=trust)
        try:
            info=await client.async_get_device_info()
        except api.SagemcomAuthError:
            raise InvalidAuth("Modem rejected login") from None
        except api.SagemcomError as err:
            safe=BindingError("Sagemcom native interface unavailable");safe.support_reason=classify(err)
            raise safe from None
        if str(info.get("ModelName","")).upper()!="FAST3896_MAGYAR" or str(info.get("ModelNumber") or "").upper() not in ("","FAST3896"):
            raise WrongModel("Unexpected authenticated Sagemcom model")
        # Prefer serial; not using an IP address as identity. MAC if native firmware omits serial.
        ident=info.get("SerialNumber") or info.get("MACAddress")
        return _binding(model,ident,fingerprint=trust)
    return await hass.async_add_executor_job(_sync_bind,model,host,username,password,trust)


def http_identity(model,host):
    if model not in HTTP:
        raise WrongModel("Not a native HTTP model")
    # Reject known MD5-v2 marker when attempting 5670.
    if model=="sagemcom_fast5670":
        from .probe import read_public, SCRIPT
        from time import monotonic
        body,_=read_public(host,80,SCRIPT,monotonic()+3)
        if not body or b"F@st 5655v2" in body:
            raise WrongModel("Unexpected Sagemcom native interface")
    return adapter(model,"api").discover_identity(host)


def same_binding(binding, entry):
    if binding.model!=entry.data.get("modem_model") or not isinstance(entry.unique_id,str) or not compare_digest(binding.identifier,entry.unique_id):
        return False
    for key in ("serial","mac","device_mac","cm_serial","cm_mac"):
        if key in entry.data and (key not in binding.data or entry.data[key]!=binding.data[key]):
            return False
    return True


def entry_data(binding,host,username,password):
    return {"modem_model":binding.model,"host":host,"username":username,"password":password,**binding.data}
