"""Hourly refresh: trips → spots → forecasts → scores → windows → pings."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import date, datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .alerts import AlertTracker, SentAlert, build_day_plan, format_window_alert
from .const import (CALENDAR_LOOKAHEAD_DAYS, CELL_DEG, DEFAULT_PLAN_TIME, DOMAIN,
                    TRIP_SURF_RADIUS_KM, UPDATE_INTERVAL_MIN)
from .models import (ActivityResult, ConditionsData, Spot, SpotResult, Trip, Window)
from .openmeteo import OpenMeteoError, fetch_hours, geocode
from .scoring import ACTIVITIES
from .settings import Settings
from .spot_finder import SpotLookupError, find_trip_surf_spots, slugify
from .trips import trip_from_event, trip_is_on, trip_is_watched, trip_label
from .windows import find_good_windows, next_window

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1


def event_span(start, end) -> tuple[date, date] | None:
    """(first day, day after the last day) for a calendar event.

    All-day events already end on the day after. Timed events end on their own
    local date, unless they end exactly at midnight.
    """
    s, e = _to_date(start), _to_date(end)
    if s is None or e is None:
        return None
    end_dt = dt_util.parse_datetime(end) if isinstance(end, str) else (
        end if isinstance(end, datetime) else None)
    if end_dt is not None:
        local = dt_util.as_local(end_dt)
        if (local.hour, local.minute, local.second) != (0, 0, 0):
            e = e + timedelta(days=1)
    return s, e


def _to_date(value) -> date | None:
    if isinstance(value, datetime):
        return dt_util.as_local(value).date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        if parsed is not None:
            return dt_util.as_local(parsed).date()
        return dt_util.parse_date(value)
    return None


def manual_trip(d: dict) -> Trip:
    return Trip(id=d["id"], title=d.get("title") or d["place"], place=d["place"],
                activities=frozenset(d["activities"]), start=date.fromisoformat(d["start"]),
                end=date.fromisoformat(d["end"]), source="manual")


class ConditionsCoordinator(DataUpdateCoordinator[ConditionsData]):
    """Owns the refresh cycle, alert memory and trip-spot cache."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(minutes=UPDATE_INTERVAL_MIN))
        self.entry = entry
        self._store: Store[dict] = Store(hass, STORE_VERSION, f"{DOMAIN}.state")
        self._tracker = AlertTracker([])
        self._trip_cache: dict[str, dict] = {}
        self._last_trips: list[Trip] = []
        self._last_trip_spots: dict[str, list[Spot]] = {}
        self._plans_sent: dict[str, str] = {}
        self._complete = True
        self._loaded = False

    # ---- lifecycle -------------------------------------------------------
    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self._tracker = AlertTracker(
            [SentAlert.from_dict(d) for d in stored.get("sent_alerts", [])])
        self._trip_cache = stored.get("trip_spots", {})
        self._plans_sent = stored.get("plans_sent", {})
        self._loaded = True
        hh, mm, *_ = (self.entry.options.get("plan_time") or DEFAULT_PLAN_TIME).split(":")
        self._plan_hour = int(hh)
        # Check every hour: each trip gets its plan at plan_time in the trip's own timezone.
        self.entry.async_on_unload(async_track_time_change(
            self.hass, self._async_send_day_plans, minute=int(mm), second=0))

    async def _async_save(self) -> None:
        await self._store.async_save({
            "sent_alerts": [s.to_dict() for s in self._tracker.sent],
            "trip_spots": self._trip_cache,
            "plans_sent": self._plans_sent,
        })

    # ---- trips -----------------------------------------------------------
    async def _async_trips(self, today: date) -> tuple[list[Trip], bool]:
        """Watched trips, and whether the calendar was read successfully."""
        trips: list[Trip] = [manual_trip(d) for d in self.entry.options.get("manual_trips", [])]
        entity = self.entry.options.get("calendar_entity")
        if entity:
            start = dt_util.start_of_local_day()
            try:
                resp = await self.hass.services.async_call(
                    "calendar", "get_events",
                    {"entity_id": entity, "start_date_time": start,
                     "end_date_time": start + timedelta(days=CALENDAR_LOOKAHEAD_DAYS)},
                    blocking=True, return_response=True)
            except Exception as err:  # noqa: BLE001 - calendar may be down; keep going
                _LOGGER.warning("Couldn't read calendar %s, keeping last known trips: %s",
                                entity, err)
                manual_ids = {t.id for t in trips}
                kept = trips + [t for t in self._last_trips
                                if t.source == "calendar" and t.id not in manual_ids]
                return [t for t in kept if trip_is_watched(t, today)], False
            for ev in (resp or {}).get(entity, {}).get("events", []):
                span = event_span(ev.get("start"), ev.get("end"))
                if span is None:
                    continue
                s, e = span
                summary = ev.get("summary", "")
                trip = trip_from_event(f"{slugify(summary)}_{s.isoformat()}", summary,
                                       ev.get("location"), s, e)
                if trip:
                    trips.append(trip)
        watched = [t for t in trips if trip_is_watched(t, today)]
        self._last_trips = watched
        return watched, True

    def _tell(self, trip: Trip, kind: str, title: str, message: str) -> None:
        persistent_notification.async_create(
            self.hass, message, title=f"Conditions Watcher: {title}",
            notification_id=f"{DOMAIN}_{kind}_{slugify(trip.id)}")

    async def _async_trip_spots(self, trip: Trip) -> list[Spot]:
        """Spots for a trip. On a temporary failure, keeps the last known spots
        and marks this refresh incomplete, so it's retried next hour."""
        key = f"{trip.id}|{trip.place}"
        try:
            spots = await self._async_lookup_trip_spots(trip, key)
        except (OpenMeteoError, SpotLookupError) as err:
            _LOGGER.warning("Looking up spots for %s failed, will retry: %s", trip.title, err)
            self._complete = False
            return self._last_trip_spots.get(key, [])
        self._last_trip_spots[key] = spots
        return spots

    async def _async_lookup_trip_spots(self, trip: Trip, key: str) -> list[Spot]:
        cached = self._trip_cache.get(key)
        if cached is None:
            session = async_get_clientsession(self.hass)
            label = trip_label(trip)
            geo = None
            for place in dict.fromkeys([trip.place, label]):
                geo = await geocode(session, place)
                if geo is not None:
                    break
            if geo is None:
                self._tell(trip, "trip", "trip location not found",
                           f"Couldn't find where “{trip.title}” is (looked up “{trip.place}”). "
                           "Put a town name in the event's location, or add the trip by hand "
                           "in Conditions Watcher's options.")
                self._trip_cache[key] = {"failed": True}
                return []
            lat, lon, _ = geo
            spots: list[Spot] = []
            if "surf" in trip.activities:
                found = await find_trip_surf_spots(session, trip, lat, lon,
                                                   radius_km=TRIP_SURF_RADIUS_KM, label=label)
                if not found:
                    self._tell(trip, "nosurf", "no surf spots found",
                               f"No surf spots found within {TRIP_SURF_RADIUS_KM} km of {label} "
                               f"for “{trip.title}”. Add the breaks you want watched with "
                               "“Add a spot” in Conditions Watcher's options.")
                spots += found
            if "snorkel" in trip.activities:
                found = await find_trip_surf_spots(session, trip, lat, lon,
                                                   radius_km=TRIP_SURF_RADIUS_KM, label=label,
                                                   activity="snorkel")
                if not found:
                    self._tell(trip, "nosnorkel", "no snorkel spots found",
                               f"No snorkel spots or beaches found within {TRIP_SURF_RADIUS_KM} km "
                               f"of {label} for “{trip.title}”. Add one with “Add a spot” in "
                               "Conditions Watcher's options.")
                spots += found
            if "ski" in trip.activities:
                spots.append(Spot(id=f"trip_{slugify(label)}_ski", name=label, lat=lat, lon=lon,
                                  activities=("ski",), source="trip", trip_id=trip.id))
            if "mtb" in trip.activities:
                spots.append(Spot(id=f"trip_{slugify(label)}_ride", name=label, lat=lat, lon=lon,
                                  activities=("mtb",), drying="normal", source="trip",
                                  trip_id=trip.id))
            cached = {"spots": [s.to_dict() for s in spots]}
            self._trip_cache[key] = cached
        if cached.get("failed"):
            return []
        return [Spot.from_dict(d) for d in cached["spots"]]

    # ---- refresh ---------------------------------------------------------
    async def _async_update_data(self) -> ConditionsData:
        if not self._loaded:
            await self.async_load()
        now = dt_util.utcnow()
        today = dt_util.now().date()
        settings = Settings.from_options(self.entry.options)

        spots = [Spot.from_dict(d) for d in self.entry.options.get("spots", [])]
        trips, trips_ok = await self._async_trips(today)
        self._complete = trips_ok
        for trip in trips:
            spots += await self._async_trip_spots(trip)
        if trips_ok:
            live_keys = {f"{t.id}|{t.place}" for t in trips}
            self._trip_cache = {k: v for k, v in self._trip_cache.items() if k in live_keys}
            self._last_trip_spots = {k: v for k, v in self._last_trip_spots.items()
                                     if k in live_keys}

        cells: dict[tuple[int, int], list[Spot]] = {}
        for s in spots:
            cells.setdefault((round(s.lat / CELL_DEG), round(s.lon / CELL_DEG)), []).append(s)

        session = async_get_clientsession(self.hass)

        async def fetch(group: list[Spot]):
            first = group[0]
            need_marine = any(a in s.activities for s in group for a in ("surf", "snorkel"))
            try:
                return await fetch_hours(session, first.lat, first.lon, need_marine)
            except OpenMeteoError as err:
                return err

        results = await asyncio.gather(*(fetch(g) for g in cells.values()))

        out: dict[str, SpotResult] = {}
        for group, result in zip(cells.values(), results):
            for spot in group:
                if isinstance(result, Exception):
                    _LOGGER.warning("Forecast for %s failed: %s", spot.name, result)
                    out[spot.id] = SpotResult(spot, [], {}, error=str(result))
                    continue
                hours, offset = result
                spot = replace(spot, utc_offset_s=offset)
                acts = {}
                for key in spot.activities:
                    act = ACTIVITIES.get(key)
                    if act is None:
                        continue
                    scores = act.score_hours(hours, spot, settings)
                    acts[key] = ActivityResult(
                        scores, find_good_windows(scores, hours, spot, act, settings.window, now))
                out[spot.id] = SpotResult(spot, hours, acts)

        if spots and all(r.error for r in out.values()):
            raise UpdateFailed("Couldn't fetch any forecast: "
                               + next(iter(out.values())).error)

        all_windows = [w for r in out.values() for a in r.activities.values() for w in a.windows]
        data = ConditionsData(spots=out, active_trips=trips, best=next_window(all_windows, now),
                              complete=self._complete)

        on_trip = any(trip_is_on(t, today) for t in trips)
        if not on_trip:
            home_windows = [w for w in all_windows if out[w.spot_id].spot.source == "home"]
            ok_ids = {sid for sid, r in out.items() if r.error is None}
            # Don't let a failed fetch look like "every window got cancelled".
            failed_ids = set(out) - ok_ids
            kept_sent = [s for s in self._tracker.sent if s.spot_id in failed_ids]
            tracker = AlertTracker([s for s in self._tracker.sent if s.spot_id not in failed_ids])
            events = tracker.update(home_windows, now)
            self._tracker = AlertTracker(tracker.sent + kept_sent)
            for ev in events:
                spot = out[ev.sent.spot_id].spot if ev.sent.spot_id in out else None
                if spot is not None:
                    await self._async_notify(*format_window_alert(ev, spot))
        await self._async_save()
        return data

    # ---- notifications ---------------------------------------------------
    async def _async_notify(self, title: str, message: str) -> None:
        service = self.entry.options.get("notify_service")
        if not service:
            return
        if not self.hass.services.has_service("notify", service):
            _LOGGER.warning("Notify service notify.%s not found", service)
            return
        await self.hass.services.async_call("notify", service,
                                            {"title": title, "message": message}, blocking=False)

    @callback
    def _async_send_day_plans(self, now: datetime) -> None:
        self.hass.async_create_task(self._async_day_plans())

    async def _async_day_plans(self) -> None:
        data = self.data
        if data is None:
            return
        utc_now = dt_util.utcnow()
        spots = {sid: r.spot for sid, r in data.spots.items()}
        windows: list[Window] = [w for r in data.spots.values()
                                 for a in r.activities.values() for w in a.windows]
        sent_any = False
        for trip in data.active_trips:
            trip_spots = {k: s for k, s in spots.items() if s.trip_id == trip.id}
            if trip_spots:
                offset = next(iter(trip_spots.values())).utc_offset_s
                local_now = utc_now + timedelta(seconds=offset)
            else:
                local_now = dt_util.now()
            if local_now.hour != self._plan_hour:
                continue
            tomorrow = local_now.date() + timedelta(days=1)
            if not trip_is_on(trip, tomorrow) or self._plans_sent.get(trip.id) == tomorrow.isoformat():
                continue
            await self._async_notify(*build_day_plan(trip, tomorrow, windows, trip_spots))
            self._plans_sent[trip.id] = tomorrow.isoformat()
            sent_any = True
        if sent_any:
            await self._async_save()
