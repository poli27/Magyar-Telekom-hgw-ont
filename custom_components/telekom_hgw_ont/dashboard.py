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

from .registry import DOMAIN,MODELS,entry_model
from .dashboard_data import describe_entity,channel_rows,interfaces,measurements,documents_log,freshness,nat_rules

_LOGGER=logging.getLogger(__name__)
_KEY=f"{DOMAIN}.sidebar"
_PATHS=("telekom-hgw-ont","telekom-hgw-ont-modems","telekom-hgw-ont-monitor")
_ASSET="/telekom_hgw_ont_assets/panel-0.1.1.js"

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
            state.websocket=True
        if state.path and frontend.async_panel_exists(hass,state.path):return
        state.path=None
        for path in _PATHS:
            if frontend.async_panel_exists(hass,path):continue
            try:
                await panel_custom.async_register_panel(hass,frontend_url_path=path,
                    webcomponent_name="telekom-hgw-ont-panel",sidebar_title="Telekom HGW és ONT",
                    sidebar_icon="mdi:router-network",module_url=_ASSET,require_admin=True,
                    config={"version":"0.1.1"})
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
        items=[]
        for entity in er.async_entries_for_config_entry(registry,entry.entry_id):
            item=describe_entity(entity,entry,hass.states.get(entity.entity_id))
            if item:
                if pending and item["domain"] in ("switch","select","button"):item["available"]=False
                items.append(item)
        items.sort(key=lambda i:(i["group"],i["name"].casefold()))
        device_ids=sorted({e.device_id for e in er.async_entries_for_config_entry(registry,entry.entry_id)
                           if e.platform==DOMAIN and e.device_id and e.config_entry_id==entry.entry_id})
        output.append({"entry_id":entry.entry_id,"title":entry.title,"model":model,"model_name":MODELS[model],
          "device_id":device_ids[0] if len(device_ids)==1 else None,
          "pending":pending,"freshness":freshness(coord,raw,pending),
          "entities":items,"channels":channel_rows(raw,model),"interfaces":interfaces(raw),
          "measurements":measurements(raw),"events":documents_log(raw),"nat_rules":nat_rules(raw)})
    return {"entries":output,"version":"0.1.1"}

@websocket_api.websocket_command({"type":f"{DOMAIN}/dashboard"})
@websocket_api.require_admin
@callback
def ws_snapshot(hass,connection,msg):
    connection.send_result(msg["id"],build_snapshot(hass))
