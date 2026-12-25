"""Conditions Watcher: scores surf, snorkel, ski and MTB conditions for your spots."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import FIRST_SEED_IDS, HOME_SPOTS_ICELAND
from .coordinator import ConditionsCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]

type ConditionsConfigEntry = ConfigEntry[ConditionsCoordinator]


def _add_new_builtin_spots(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Give existing installs the built-in spots added since they were set up.

    seeded_ids records every built-in spot already offered, so one the user removed
    is never added back. Installs that turned the Iceland spots down get none."""
    opts = entry.options
    spots = list(opts.get("spots", []))
    have = {s["id"] for s in spots}
    if "seeded_ids" in opts:
        offered = set(opts["seeded_ids"])
    elif have & set(FIRST_SEED_IDS):
        offered = set(FIRST_SEED_IDS)
    else:
        return
    new = [dict(s) for s in HOME_SPOTS_ICELAND if s["id"] not in offered and s["id"] not in have]
    all_ids = [s["id"] for s in HOME_SPOTS_ICELAND]
    if not new and opts.get("seeded_ids") == all_ids:
        return
    hass.config_entries.async_update_entry(
        entry, options={**opts, "spots": spots + new, "seeded_ids": all_ids})


async def async_setup_entry(hass: HomeAssistant, entry: ConditionsConfigEntry) -> bool:
    _add_new_builtin_spots(hass, entry)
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
