"""Read-only local channel viewers; selections never interact with the modem."""
from __future__ import annotations

from math import isfinite

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers import entity_registry as er

from . import Fast3896ConfigEntry
from .entity import Fast3896Entity
from .const import DOMAIN


VIEWS = (
    (SelectEntityDescription(key="ds30_channels_view", name="DS 3.0 · Letöltési csatornák", icon="mdi:download-network"), "downstreams", "3.0"),
    (SelectEntityDescription(key="ds31_channels_view", name="DS 3.1 · Letöltési csatornák", icon="mdi:download-network"), "downstreams", "3.1"),
    (SelectEntityDescription(key="us_channels_view", name="US · Feltöltési csatornák", icon="mdi:upload-network"), "upstreams", None),
)

EMPTY = "Nincs csatornaadat"
def _number(value, unit, decimals=1):
    if value is None:
        return "–"
    return f"{value:.{decimals}f} {unit}"


def _label(row, direction):
    """Short single-line options for narrow mobile menus."""
    freq = row.get("frequency_mhz")
    f = f"{freq:g} MHz" if freq is not None else "– MHz"
    power = row.get("power_dbmv")
    p = f"{power:.1f} dBmV" if power is not None else "– dBmV"
    if direction == "downstreams" and power is not None:
        p = ("🟢" if abs(power) <= 8 else "🟡" if abs(power) <= 12 else "🔴") + " " + p
    elif direction == "upstreams" and power is not None:
        p = ("🟢" if 32 <= power < 50 else "🟡" if 50 <= power <= 54 else "🔴") + " " + p
    parts = [f"CH {row.get('id', '–')}", f, p]
    if direction == "downstreams":
        snr = row.get("snr_db")
        if isinstance(snr, (int, float)) and not isinstance(snr, bool) and isfinite(snr):
            parts.append(("🟢" if snr >= 36 else "🔴") + f" {snr:g} dB")
        else:
            parts.append("– dB")
    if row.get("locked") is False:
        parts.append("✗")
    return " · ".join(parts)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Fast3896ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    registry = er.async_get(hass)
    prefix = entry.unique_id or entry.entry_id
    # Remove the retired, read-only experimental control, not the modem sensors.
    old_view = registry.async_get_entity_id("select", DOMAIN, f"{prefix}_wifi_bridge_view")
    if old_view is not None:
        registry.async_remove(old_view)
    async_add_entities(
        ChannelViewer(entry.runtime_data, description, direction, docsis)
        for description, direction, docsis in VIEWS
    )



class ChannelViewer(Fast3896Entity, SelectEntity):
    """Select a channel locally to display its latest measured data."""

    _unrecorded_attributes = frozenset({"options", "channel"})

    def __init__(self, coordinator, description, direction, docsis):
        super().__init__(coordinator, description)
        self._direction = direction
        self._docsis = docsis
        self._selected = None

    def _rows(self):
        rows = (self.coordinator.data or {}).get(self._direction) or []
        if self._docsis is not None:
            rows = [r for r in rows if r.get("docsis") == self._docsis]
        return rows

    def _selection(self, rows):
        return next((r for r in rows if r.get("id") == self._selected), rows[0] if rows else None)

    @property
    def options(self):
        return [_label(r, self._direction) for r in self._rows()] or [EMPTY]

    @property
    def current_option(self):
        row = self._selection(self._rows())
        return _label(row, self._direction) if row is not None else EMPTY

    @property
    def extra_state_attributes(self):
        row = self._selection(self._rows())
        return {"channel": row} if row is not None else {}

    async def async_select_option(self, option):
        if option == EMPTY and not self._rows():
            return
        for row in self._rows():
            if _label(row, self._direction) == option:
                self._selected = row.get("id")
                self.async_write_ha_state()
                return
        # A poll may have changed the label while the dropdown was open.
        # Preserve the selected channel ID, but never send a command to the modem.
        ch = option.split(" · ", 1)[0]
        for row in self._rows():
            if ch == f"CH {row.get('id', '–')}":
                self._selected = row.get("id")
                self.async_write_ha_state()
                return
