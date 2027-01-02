"""Small memory-only diagnostic ring; never serialize exceptions or input data."""
from __future__ import annotations

from collections import OrderedDict, deque
from datetime import datetime, timezone
from functools import wraps
import errno
import logging
import re
import ssl

from .registry import DOMAIN, MODELS, entry_model

# Keep in step with the manifest at release. No file read on HA event loop.
VERSION = "0.1.7"
KEY = f"{DOMAIN}.support_log"
MAX_EVENTS = 128
MAX_ENTRIES = 64
_LOGGER = logging.getLogger(__package__ + ".support")

STAGES = frozenset({"discovery","input","public_probe","trust","authentication","binding","setup",
                    "poll","wifi","maintenance","nat","dmz","routed_control","unload","reauth","reconfigure"})
REASONS = frozenset({"timeout","refused","unreachable","connection","tls","certificate_changed","auth","wrong_model",
                     "wrong_device","invalid_input","native_response","unavailable","unconfirmed","unknown","maintenance_pending",
                     "no_match","duplicate","success","requested","not_applied"})
_CODE = {
    "timeout":"HGW-101","refused":"HGW-102","unreachable":"HGW-103","connection":"HGW-104",
    "tls":"HGW-105","certificate_changed":"HGW-106","auth":"HGW-107","wrong_model":"HGW-108",
    "wrong_device":"HGW-109","invalid_input":"HGW-110","native_response":"HGW-111",
    "unavailable":"HGW-112","unconfirmed":"HGW-113","unknown":"HGW-114","maintenance_pending":"HGW-115",
    "no_match":"HGW-116","duplicate":"HGW-117","not_applied":"HGW-118","success":"HGW-000","requested":"HGW-001",
}
_CLASS_REASON = {
    "AuthenticationError":"auth","SagemcomAuthError":"auth","ConfigEntryAuthFailed":"auth","InvalidAuth":"auth","TokenExpired":"auth",
    "CertificateError":"tls","SagemcomCertificateError":"tls","PinChanged":"certificate_changed",
    "WrongModel":"wrong_model","WrongDevice":"wrong_device","BindingError":"native_response",
    "ConnectionUnavailable":"connection","SagemcomConnectionError":"connection","ConfigEntryNotReady":"connection",
    "SagemcomTimeoutError":"timeout","SagemcomRefusedError":"refused","SagemcomUnreachableError":"unreachable",
    "ProbeError":"connection","FormUnavailable":"unavailable","MutationUncertain":"unconfirmed",
    "KaonError":"native_response","OntError":"native_response","SagemcomError":"native_response",
    "Sagem5670Error":"native_response","Sagem5655v2Error":"native_response","UpdateFailed":"native_response",
}

def classify(err):
    """Only explicit types, controlled reason attributes, or OS errno."""
    reason=getattr(err,"support_reason",None)
    if isinstance(reason,str) and reason in REASONS:return reason
    if isinstance(err,ssl.SSLError):return "tls"
    if isinstance(err,TimeoutError):return "timeout"
    if isinstance(err,ConnectionRefusedError):return "refused"
    if isinstance(err,OSError):
        if err.errno in (errno.ENETUNREACH,errno.EHOSTUNREACH,errno.ENETDOWN,errno.EHOSTDOWN):return "unreachable"
        if err.errno==errno.ECONNREFUSED:return "refused"
        if err.errno==errno.ETIMEDOUT:return "timeout"
        return "connection"
    return _CLASS_REASON.get(type(err).__name__,"unknown")

def safe_error(error_type, message, original=None, *, reason=None):
    """HA-facing constant message with an internal enumerated reason."""
    err=error_type(message)
    err.support_reason=reason if reason in REASONS else classify(original)
    return err

def event(stage,reason,model=None):
    if stage not in STAGES or reason not in REASONS:return None
    data={"timestamp":datetime.now(timezone.utc).isoformat(timespec="seconds"),
          "stage":stage,"outcome":"ok" if reason=="success" else "requested" if reason=="requested" else "error",
          "reason":reason,"code":_CODE[reason]}
    if model in MODELS:data["model"]=model
    return data

def _rings(hass):
    # Test stubs and shutdown may not expose data. Logging must not alter runtime.
    if not isinstance(getattr(hass,"data",None),dict):return None
    return hass.data.setdefault(KEY,OrderedDict())

def operation_name(stage,args,kwargs):
    if stage=="wifi":
        field=kwargs.get("field",args[1] if len(args)>1 else None)
        band=kwargs.get("band",args[0] if args else None)
        if field=="steering":return "band_steering"
        if field in ("radio","password","ssid","security") and type(band) is int and band in (0,1,2):
            return "wifi_"+field+"_"+("24","5","6")[band]
    if stage=="maintenance":
        action=kwargs.get("action",args[0] if args else None)
        if action in ("system_reset","system_reboot"):return "factory_reset" if action=="system_reset" else "reboot"
    return None

OPERATIONS=frozenset({"factory_reset","reboot","band_steering","wifi_shared_password"}|
                     {"wifi_"+f+"_"+b for f in ("radio","password","ssid","security") for b in ("24","5","6")})

def record(hass,entry,stage,reason,operation=None):
    """Entry isolation: keys stay internal, never appear in export."""
    try:
        model=entry_model(entry);item=event(stage,reason,model)
        rings=_rings(hass)
        if item is None or rings is None:return
        if operation in OPERATIONS:item["operation"]=operation
        key=entry.entry_id
        if key not in rings:
            if len(rings)>=MAX_ENTRIES:rings.popitem(last=False)
            rings[key]=deque(maxlen=MAX_EVENTS)
        rings.move_to_end(key);rings[key].append(item)
    except Exception:
        pass

def history(hass,entry):
    rings=_rings(hass)
    return [dict(row) for row in rings.get(entry.entry_id,())] if rings is not None else []

def clear(hass,entry):
    rings=_rings(hass)
    if rings is not None:rings.pop(entry.entry_id,None)

def initial_failure(stage,reason,hint=None):
    """No entry exists: log a single safe line for user to copy manually.

    Model hint is a public preflight result, not a verified authenticated model.
    No exception, flow ID, host, user value, response or persistent custom log.
    """
    item=event(stage,reason)
    if not item:return
    model=hint if hint in MODELS or hint=="srp" else "unknown"
    _LOGGER.warning("HGW support code=%s stage=%s reason=%s model_hint=%s version=%s at=%s",
                    item["code"],item["stage"],item["reason"],model,VERSION,item["timestamp"])

def log_operation(stage):
    """Keep arguments and results out of the ring; only outcome category."""
    def decorate(fn):
        @wraps(fn)
        async def wrapper(self,*args,**kwargs):
            entry=getattr(self,"entry",None) or getattr(self,"config_entry",None)
            operation=operation_name(stage,args,kwargs)
            try:
                result=await fn(self,*args,**kwargs)
            except Exception as err:
                record(self.hass,entry,stage,classify(err),operation);raise
            reason="success"
            if result is False or isinstance(result,str) and result in ("unavailable","failed","rejected","unknown","uncertain"):
                reason="not_applied" if result in (False,"failed","rejected") else "unavailable" if result=="unavailable" else "unconfirmed"
            record(self.hass,entry,stage,reason,operation)
            return result
        return wrapper
    return decorate
