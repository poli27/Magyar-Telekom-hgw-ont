"""Dispatch the binary_sensor platform to this entry's native modem adapter."""
from .registry import setup_platform


async def async_setup_entry(hass, entry, async_add_entities):
    await setup_platform("binary_sensor",hass,entry,async_add_entities)
