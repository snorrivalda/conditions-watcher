"""Conditions Watcher: scores surf and MTB conditions for your spots."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import ConditionsCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]

type ConditionsConfigEntry = ConfigEntry[ConditionsCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: ConditionsConfigEntry) -> bool:
    coordinator = ConditionsCoordinator(hass, entry)
    await coordinator.async_load()
    entry.runtime_data = coordinator
    await coordinator.async_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: ConditionsConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConditionsConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
