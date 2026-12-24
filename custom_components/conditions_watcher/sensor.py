"""Sensors: score now, next good window (per spot + activity), and best overall."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import ConditionsConfigEntry
from .alerts import window_short
from .const import DOMAIN
from .coordinator import ConditionsCoordinator
from .models import SpotResult
from .scoring import ACTIVITIES
from .scoring.mtb import LOOKBACK_H, rain_lookback
from .scoring.ski import fresh_snow
from .windows import next_window

NO_WINDOW = "None in 7 days"
FORECAST_HOURS = 7 * 24


async def async_setup_entry(hass: HomeAssistant, entry: ConditionsConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: dict[str, SensorEntity] = {}

    @callback
    def sync_entities() -> None:
        data = coordinator.data
        wanted: dict[str, SensorEntity] = {}
        if data is not None:
            for sid, result in data.spots.items():
                for act in result.spot.activities:
                    if act not in ACTIVITIES:
                        continue
                    for cls in (ScoreNowSensor, NextWindowSensor):
                        ent = cls(coordinator, sid, act)
                        wanted[ent.unique_id] = ent
        new = [e for uid, e in wanted.items() if uid not in known]
        if new:
            known.update({e.unique_id: e for e in new})
            async_add_entities(new)
        if data is None or not data.complete:
            return  # a failed or partial read says nothing about which spots are gone
        for uid in [u for u in known if u not in wanted]:
            known.pop(uid)
        # Also clears entities left behind by spots removed while we were reloading.
        reg = er.async_get(hass)
        keep = set(wanted) | {f"{entry.entry_id}_best_next"}
        for reg_entry in er.async_entries_for_config_entry(reg, entry.entry_id):
            if reg_entry.unique_id not in keep:
                reg.async_remove(reg_entry.entity_id)

    async_add_entities([BestNextSensor(coordinator)])
    sync_entities()
    entry.async_on_unload(coordinator.async_add_listener(sync_entities))


class _Base(CoordinatorEntity[ConditionsCoordinator], SensorEntity):
    _attr_has_entity_name = False

    def __init__(self, coordinator: ConditionsCoordinator, spot_id: str, activity: str,
                 kind: str, label: str) -> None:
        super().__init__(coordinator)
        self.spot_id, self.activity = spot_id, activity
        spot = coordinator.data.spots[spot_id].spot
        act = ACTIVITIES[activity]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{spot_id}_{activity}_{kind}"
        self.entity_id = f"sensor.{spot_id}_{activity}_{kind}"
        self._attr_name = f"{spot.name} {act.label} {label}"
        self._attr_icon = {"surf": "mdi:surfing", "mtb": "mdi:bike",
                           "snorkel": "mdi:diving-snorkel", "ski": "mdi:ski"}.get(activity, "mdi:map-marker")

    @property
    def result(self) -> SpotResult | None:
        data = self.coordinator.data
        return data.spots.get(self.spot_id) if data else None

    @property
    def available(self) -> bool:
        r = self.result
        return (super().available and r is not None and r.error is None
                and self.activity in r.activities)


class ScoreNowSensor(_Base):
    # The 7-day forecast changes every hour; keep it out of the history database.
    _unrecorded_attributes = frozenset({"forecast", "reasons"})
    _attr_native_unit_of_measurement = "pts"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, spot_id, activity):
        super().__init__(coordinator, spot_id, activity, "score_now", "score")

    def _index(self) -> int | None:
        r = self.result
        start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        idx = next((i for i, h in enumerate(r.inputs) if h.time >= start), None)
        if idx is None:
            return None
        day = next((i for i in range(idx, len(r.inputs)) if r.inputs[i].is_daylight), idx)
        return day

    @property
    def native_value(self) -> int | None:
        if not self.available:
            return None
        i = self._index()
        return None if i is None else self.result.activities[self.activity].scores[i].score

    @property
    def extra_state_attributes(self) -> dict:
        if not self.available:
            return {}
        r = self.result
        scores = r.activities[self.activity].scores
        start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        first = next((i for i, h in enumerate(r.inputs) if h.time >= start), len(r.inputs))
        i = self._index()
        attrs = {
            "forecast": [{"t": s.time.isoformat(), "s": s.score,
                          "d": r.inputs[first + n].is_daylight}
                         for n, s in enumerate(scores[first:first + FORECAST_HOURS])],
            "utc_offset_s": r.spot.utc_offset_s,
            "spot": r.spot.name,
            "activity": self.activity,
        }
        if i is not None:
            h = r.inputs[i]
            attrs.update({
                "hour": h.time.isoformat(), "reasons": list(scores[i].reasons),
                "swell_m": h.swell_height_m, "period_s": h.swell_period_s,
                "wind_kmh": h.wind_kmh, "gust_kmh": h.gust_kmh, "wind_from": h.wind_from_deg,
                "rain_48h_mm": rain_lookback(r.inputs, i, LOOKBACK_H["normal"][0]),
                "drying": r.spot.drying,
                "wave_m": h.wave_height_m, "cloud_pct": h.cloud_pct, "sea_temp_c": h.sea_temp_c,
                "snow_depth_cm": None if h.snow_depth_m is None else round(h.snow_depth_m * 100),
                "fresh_snow_cm": fresh_snow(r.inputs, i), "cloud_low_pct": h.cloud_low_pct,
                "temp_c": h.temp_c,
            })
        return attrs


class NextWindowSensor(_Base):
    def __init__(self, coordinator, spot_id, activity):
        super().__init__(coordinator, spot_id, activity, "next_good_window", "next good window")

    def _window(self):
        if not self.available:
            return None
        return next_window(self.result.activities[self.activity].windows, dt_util.utcnow())

    @property
    def native_value(self) -> str | None:
        if not self.available:
            return None
        w = self._window()
        return f"{window_short(w, self.result.spot)} · {w.peak}" if w else NO_WINDOW

    @property
    def extra_state_attributes(self) -> dict:
        w = self._window()
        if w is None:
            return {}
        return {"start": w.start.isoformat(), "end": w.end.isoformat(), "peak": w.peak,
                "summary": w.summary, "spot": self.result.spot.name, "activity": w.activity}


class BestNextSensor(CoordinatorEntity[ConditionsCoordinator], SensorEntity):
    """The one line for the phone widget."""
    _attr_icon = "mdi:weather-partly-cloudy"
    _attr_name = "Conditions best next"

    def __init__(self, coordinator: ConditionsCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_best_next"
        self.entity_id = "sensor.conditions_best_next"

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data
        if data is None:
            return None
        w = data.best
        if w is None:
            return NO_WINDOW
        spot = data.spots[w.spot_id].spot
        return f"{ACTIVITIES[w.activity].emoji} {spot.name} {window_short(w, spot)} · {w.peak}"

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data
        if not data or not data.best:
            return {}
        w = data.best
        return {"spot": data.spots[w.spot_id].spot.name, "activity": w.activity,
                "start": w.start.isoformat(), "end": w.end.isoformat(),
                "peak": w.peak, "summary": w.summary,
                "trip": data.active_trips[0].title if data.active_trips else None}
