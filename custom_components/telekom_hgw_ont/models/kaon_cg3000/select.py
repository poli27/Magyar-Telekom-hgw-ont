"""Local read-only channel selection; selecting an option never writes modem."""
from homeassistant.components.select import SelectEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .sensor import device_info

def _power(value,upstream):
    if value is None:return "⚪ —"
    if upstream:
        icon="🟢" if 32<=value<50 else "🟡" if 50<=value<=54 else "🔴"
    else:
        absval=abs(value)
        icon="🟢" if absval<=8 else "🟡" if absval<=12 else "🔴"
    return f"{icon} {value:.1f} dBmV"

def _snr(value):
    return "⚪ —" if value is None else f"{'🟢' if value>=36 else '🔴'} {value:.1f} dB"

def options_for(rows,upstream=False):
    result=[]
    for row in rows:
        key=(row.get("index"),row.get("id"))
        label=f"CH {row.get('id')} · #{row.get('index')}"
        if not row.get("locked"):
            label+=" · Nincs lock"
        else:
            f=row.get("frequency_mhz")
            if f is not None:label+=f" · {f:g} MHz"
            label+=" · "+_power(row.get("power_dbmv"),upstream)
            if not upstream:label+=" · "+_snr(row.get("snr_db"))
        result.append((key,label,row))
    return result

async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([ChannelSelect(entry.runtime_data,entry,key,name) for key,name in (
        ("ds30_table","DS 3.0 · Letöltési csatornák"),
        ("ds31_table","DS 3.1 · Letöltési csatornák"),
        ("us_table","US · Feltöltési csatornák"))])

class ChannelSelect(CoordinatorEntity,SelectEntity):
    _attr_has_entity_name=True
    _attr_icon="mdi:signal"
    def __init__(self,coordinator,entry,key,name):
        super().__init__(coordinator)
        self.key=key
        self.selected=None
        self._attr_name=name
        self._attr_unique_id=entry.entry_id+"_"+key+"_select"
        self._attr_device_info=device_info(entry,coordinator)
    def _options(self):
        return options_for((self.coordinator.data or {}).get(self.key,[]),self.key=="us_table")
    @property
    def available(self):
        return super().available and bool(self._options())
    @property
    def options(self):
        return [label for _,label,_ in self._options()]
    @property
    def current_option(self):
        opts=self._options()
        if not opts:return None
        return next((label for key,label,_ in opts if key==self.selected),opts[0][1])
    async def async_select_option(self,option):
        for key,label,_ in self._options():
            if label==option:self.selected=key;self.async_write_ha_state();return
    @property
    def extra_state_attributes(self):
        opts=self._options()
        if not opts:return {}
        return {"channel":next((row for key,_,row in opts if key==self.selected),opts[0][2])}
