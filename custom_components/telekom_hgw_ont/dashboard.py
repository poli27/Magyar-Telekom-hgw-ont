"""One local HA sidebar panel; no Lovelace storage or user dashboard mutation."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from dataclasses import dataclass,field
from typing import Any

from homeassistant.components import frontend,panel_custom,websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later

from .diagnostics import build_diagnostics
from .fault_report import build_report, load_contact, save_contact, delete_contact, offer_contact, dismiss_contact
from .registry import DOMAIN,MODELS,entry_model
from .dashboard_data import describe_entity,channel_rows,interfaces,measurements,documents_log,freshness,nat_rules,client_snapshot

_LOGGER=logging.getLogger(__name__)
_KEY=f"{DOMAIN}.sidebar"
_PATHS=("telekom-hgw-ont","telekom-hgw-ont-modems","telekom-hgw-ont-monitor")
_ASSET="/telekom_hgw_ont_assets/panel-0.1.4.js"

@dataclass
class PanelState:
    entries:set[str]=field(default_factory=set)
    lock:asyncio.Lock=field(default_factory=asyncio.Lock)
    path:str|None=None
    assets:bool=False
    websocket:bool=False
    cancel_remove:Any=None

def _state(hass):
    if _KEY not in hass.data:hass.data[_KEY]=PanelState()
    return hass.data[_KEY]

async def async_add_entry(hass,entry):
    """Register once, without overriding an existing unrelated panel."""
    state=_state(hass)
    async with state.lock:
        state.entries.add(entry.entry_id)
        if state.cancel_remove:
            state.cancel_remove();state.cancel_remove=None
        if not state.assets:
            await hass.http.async_register_static_paths([StaticPathConfig(_ASSET,str(Path(__file__).parent/"www"/"panel.js"),False)])
            state.assets=True
        if not state.websocket:
            websocket_api.async_register_command(hass,ws_snapshot)
            websocket_api.async_register_command(hass,ws_support_export)
            websocket_api.async_register_command(hass,ws_fault_report)
            state.websocket=True
        if state.path and frontend.async_panel_exists(hass,state.path):return
        state.path=None
        for path in _PATHS:
            if frontend.async_panel_exists(hass,path):continue
            try:
                await panel_custom.async_register_panel(hass,frontend_url_path=path,
                    webcomponent_name="telekom-hgw-ont-panel",sidebar_title="Telekom HGW és ONT",
                    sidebar_icon="mdi:router-network",module_url=_ASSET,require_admin=True,
                    config={"version":"0.1.4"})
            except ValueError:
                # Another integration may register the same route during startup.
                continue
            state.path=path
            break
        if not state.path:
            _LOGGER.warning("Telekom modem sidebar route is already in use; no existing panel changed")

@callback
def async_remove_entry(hass,entry):
    """Keep panel during HA reload; remove our sidebar only after last unload."""
    state=hass.data.get(_KEY)
    if state is None:return
    state.entries.discard(entry.entry_id)
    if state.entries or state.cancel_remove is not None:return

    @callback
    def remove_if_empty(_now):
        state.cancel_remove=None
        if not state.entries and state.path is not None:
            frontend.async_remove_panel(hass,state.path,warn_if_unknown=False)
            state.path=None
    state.cancel_remove=async_call_later(hass,15,remove_if_empty)

@callback
def build_snapshot(hass):
    """Allowlist the active entries and their registry entities. No live modem requests."""
    registry=er.async_get(hass)
    state=hass.data.get(_KEY)
    output=[]
    for entry in hass.config_entries.async_entries(DOMAIN):
        if state is None or entry.entry_id not in state.entries:continue
        model=entry_model(entry)
        coord=getattr(entry,"runtime_data",None)
        if coord is None:continue
        raw=coord.data or {}
        pending=bool(entry.options.get("factory_reset_pending"))
        age=freshness(coord,raw,pending)
        items=[]
        for entity in er.async_entries_for_config_entry(registry,entry.entry_id):
            item=describe_entity(entity,entry,hass.states.get(entity.entity_id))
            if item:
                if pending and item["domain"] in ("switch","select","button"):item["available"]=False
                if model=="sagemcom_fast3896":
                    # Guard the panel against stale HA entity states between
                    # native poll update and state-machine propagation.
                    net=raw.get("network") or {}
                    routed=net.get("mode")=="router" and net.get("bridge_mode")=="OFF"
                    if item["domain"]=="switch" and (not routed or pending or age.get("status")!="fresh"):
                        item["available"]=False
                        item["value"]=None
                    if item["key"]=="network_bridge_mode":
                        value=net.get("bridge_mode")
                        item["value"]=value if value in ("ON","OFF") else None
                        item["available"]=not pending and age.get("status")=="fresh" and item["value"] is not None
                    if item["key"] in ("network_wifi24_enable","network_wifi5_enable"):
                        key=item["key"].removeprefix("network_").replace("_enable","_operational")
                        value=net.get(key)
                        item["value"]=value if type(value) is bool else None
                        item["available"]=not pending and age.get("status")=="fresh" and type(value) is bool
                items.append(item)
        items.sort(key=lambda i:(i["group"],i["name"].casefold()))
        device_ids=sorted({e.device_id for e in er.async_entries_for_config_entry(registry,entry.entry_id)
                           if e.platform==DOMAIN and e.device_id and e.config_entry_id==entry.entry_id})
        output.append({"entry_id":entry.entry_id,"title":entry.title,"model":model,"model_name":MODELS[model],
          "device_id":device_ids[0] if len(device_ids)==1 else None,
          "pending":pending,"freshness":age,
          "entities":items,"channels":channel_rows(raw,model),"interfaces":interfaces(raw),
          "measurements":measurements(raw),"events":documents_log(raw),
          "nat_rules":nat_rules(raw) if model!="sagemcom_fast3896" or ((raw.get("network") or {}).get("mode")=="router" and (raw.get("network") or {}).get("bridge_mode")=="OFF") else None,
          "clients":client_snapshot(raw,model,age,pending)})
    return {"entries":output,"version":"0.1.4"}

@websocket_api.websocket_command({"type":f"{DOMAIN}/dashboard"})
@websocket_api.require_admin
@callback
def ws_snapshot(hass,connection,msg):
    connection.send_result(msg["id"],build_snapshot(hass))

@websocket_api.websocket_command({"type":f"{DOMAIN}/support_export","entry_id":str})
@websocket_api.require_admin
@callback
def ws_support_export(hass,connection,msg):
    state=hass.data.get(_KEY)
    requested=msg.get("entry_id")
    if state is not None and isinstance(requested,str) and requested in state.entries:
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.entry_id==requested:
                connection.send_result(msg["id"],build_diagnostics(hass,entry))
                return
    connection.send_error(msg["id"],"not_found","Modem diagnostic report unavailable")

@websocket_api.websocket_command({
    "type":f"{DOMAIN}/fault_report",
    "entry_id":str,
    "action":str,
    "contact":dict,
    "include_contact":bool,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_fault_report(hass,connection,msg):
    """Explicit admin interaction only; no auto-send, no default inclusion."""
    state=hass.data.get(_KEY)
    requested=msg.get("entry_id")
    entry=next((e for e in hass.config_entries.async_entries(DOMAIN)
                if state is not None and isinstance(requested,str) and requested in state.entries and e.entry_id==requested
                and e.unique_id),None)
    if entry is None:
        connection.send_error(msg["id"],"not_found","Fault report unavailable")
        return
    try:
        action=msg["action"]
        if action=="offer":
            result={"offer":await offer_contact(hass,entry.unique_id)}
        elif action=="dismiss":
            await dismiss_contact(hass,entry.unique_id)
            result={"offer":False}
        elif action=="load":
            result={"contact":await load_contact(hass,entry.unique_id)}
        elif action=="save":
            result={"contact":await save_contact(hass,entry.unique_id,msg.get("contact"))}
        elif action=="delete":
            await delete_contact(hass,entry.unique_id)
            result={"contact":{}}
        elif action=="preview":
            contact=await load_contact(hass,entry.unique_id) if msg.get("include_contact") is True else None
            result=build_report(hass,entry,contact=contact)
        else:
            raise ValueError("Invalid action")
        # A concurrent unload must not reveal a different or removed entry.
        if requested not in state.entries:
            connection.send_error(msg["id"],"not_found","Fault report unavailable")
            return
        connection.send_result(msg["id"],result)
    except ValueError:
        connection.send_error(msg["id"],"invalid_input","Invalid fault report or contact data")
    except Exception:
        connection.send_error(msg["id"],"unavailable","Fault report currently unavailable")
