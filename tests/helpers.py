"""Fakes for Home Assistant-level tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from homeassistant.core import ServiceResponse, SupportsResponse
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.conditions_watcher.const import DOMAIN, HOME_SPOTS_ICELAND
from custom_components.conditions_watcher.models import Spot
from custom_components.conditions_watcher.openmeteo import OpenMeteoError

from custom_components.conditions_watcher.models import HourInputs

DAY_HOURS_UTC = range(10, 17)


def make_hours(now: datetime, good: set[datetime] | None = None,
               utc_offset: int = 0) -> tuple[list[HourInputs], int]:
    """5 past + 7 forecast days. Daylight 10–16 UTC. Good hours: mellow and calm."""
    good = good or set()
    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(days=5)
    hours = []
    for i in range(12 * 24):
        t = start + timedelta(hours=i)
        ok = t in good
        hours.append(HourInputs(
            time=t, is_daylight=t.hour in DAY_HOURS_UTC,
            swell_height_m=1.5, swell_period_s=11,
            wind_kmh=5 if ok else 25, gust_kmh=8 if ok else 40, wind_from_deg=180,
            precip_mm=0.0, temp_c=8, soil_moisture=0.2))
    return hours, utc_offset


def hours_between(start: datetime, end: datetime) -> set[datetime]:
    out, t = set(), start
    while t < end:
        out.add(t)
        t += timedelta(hours=1)
    return out


NOW = datetime(2026, 12, 18, 9, tzinfo=timezone.utc)  # Friday
GOOD = hours_between(NOW + timedelta(hours=26), NOW + timedelta(hours=29))  # Sat 11–14
MOD = "custom_components.conditions_watcher.coordinator"


def options(**extra):
    return {"spots": [dict(s) for s in HOME_SPOTS_ICELAND], "manual_trips": [],
            "surf": {}, "mtb": {}, "window": {}, "notify_service": "mobile_app_iphone",
            "seeded_ids": [s["id"] for s in HOME_SPOTS_ICELAND], **extra}


class FakeFetch:
    def __init__(self, good=GOOD, fail_cells=(), offset=0):
        self.calls = []
        self.good = good
        self.fail_cells = fail_cells
        self.offset = offset

    async def __call__(self, session, lat, lon, need_marine):
        self.calls.append((lat, lon, need_marine))
        if any(abs(lat - a) < 0.03 and abs(lon - b) < 0.03 for a, b in self.fail_cells):
            raise OpenMeteoError("boom")
        return make_hours(NOW, self.good, self.offset)


async def setup(hass, opts, fetch, freezer, geocode=None, finder=None, events=None):
    freezer.move_to(NOW)
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    if events is not None:
        async def get_events(call) -> ServiceResponse:
            if events and events[0] == "FAIL":
                from homeassistant.exceptions import HomeAssistantError
                raise HomeAssistantError("calendar down")
            return {e: {"events": events} for e in call.data["entity_id"]} \
                if isinstance(call.data["entity_id"], list) else {call.data["entity_id"]: {"events": events}}
        hass.services.async_register("calendar", "get_events", get_events,
                                     supports_response=SupportsResponse.ONLY)
    entry = MockConfigEntry(domain=DOMAIN, title="Conditions Watcher", data={}, options=opts)
    entry.add_to_hass(hass)
    with patch(f"{MOD}.fetch_hours", fetch), \
         patch(f"{MOD}.geocode", geocode or _no_geocode), \
         patch(f"{MOD}.find_trip_surf_spots", finder or _no_spots):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry, notify


async def _no_geocode(session, place):
    return None


async def _no_spots(session, trip, lat, lon, **kw):
    return []




TRIP_EVENT = {"summary": "Surf + bike – Ericeira", "location": "",
              "start": "2026-12-22", "end": "2026-12-27", "description": ""}


async def _geo_ericeira(session, place):
    return (38.96, -9.41, "Ericeira")


async def _finder(session, trip, lat, lon, **kw):
    return [Spot("trip_ericeira_1", "Praia do Norte", 38.97, -9.42, ("surf",),
                 offshore_from_deg=90, source="trip", trip_id=trip.id)]
