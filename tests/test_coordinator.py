from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from homeassistant.core import ServiceResponse, SupportsResponse
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry, async_fire_time_changed, async_mock_service)

from custom_components.conditions_watcher.const import DOMAIN, HOME_SPOTS_ICELAND
from custom_components.conditions_watcher.models import Spot
from custom_components.conditions_watcher.openmeteo import OpenMeteoError

from .helpers import hours_between, make_hours

pytestmark = pytest.mark.usefixtures("auto_enable_custom_integrations")
NOW = datetime(2026, 12, 18, 9, tzinfo=timezone.utc)  # Friday
GOOD = hours_between(NOW + timedelta(hours=26), NOW + timedelta(hours=29))  # Sat 11–14
MOD = "custom_components.conditions_watcher.coordinator"


def options(**extra):
    return {"spots": [dict(s) for s in HOME_SPOTS_ICELAND], "manual_trips": [],
            "surf": {}, "mtb": {}, "window": {}, "notify_service": "mobile_app_iphone", **extra}


class FakeFetch:
    def __init__(self, good=GOOD, fail_cells=()):
        self.calls = []
        self.good = good
        self.fail_cells = fail_cells

    async def __call__(self, session, lat, lon, need_marine):
        self.calls.append((lat, lon, need_marine))
        if any(abs(lat - a) < 0.03 and abs(lon - b) < 0.03 for a, b in self.fail_cells):
            raise OpenMeteoError("boom")
        return make_hours(NOW, self.good)


async def setup(hass, opts, fetch, freezer, geocode=None, finder=None, events=None):
    freezer.move_to(NOW)
    notify = async_mock_service(hass, "notify", "mobile_app_iphone")
    if events is not None:
        async def get_events(call) -> ServiceResponse:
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


async def test_home_spots_scored(hass, freezer):
    entry, _ = await setup(hass, options(), FakeFetch(), freezer)
    data = entry.runtime_data.data
    assert set(data.spots) == {"thorlakshofn", "grindavik", "sandvik"}
    assert "surf" in data.spots["grindavik"].activities
    assert data.best is not None and data.best.peak == 100


async def test_shared_cell_fetched_once(hass, freezer):
    opts = options()
    opts["spots"].append({"id": "grindavik2", "name": "Grindavík 2", "lat": 63.845,
                          "lon": -22.44, "activities": ["surf"]})
    fetch = FakeFetch()
    await setup(hass, opts, fetch, freezer)
    assert len(fetch.calls) == 3


async def test_one_spot_failure_isolated(hass, freezer):
    entry, _ = await setup(hass, options(), FakeFetch(fail_cells=[(63.84, -22.43)]), freezer)
    spots = entry.runtime_data.data.spots
    assert spots["grindavik"].error
    assert spots["sandvik"].error is None


async def test_all_fail_raises_update_failed(hass, freezer):
    fetch = FakeFetch(fail_cells=[(s["lat"], s["lon"]) for s in HOME_SPOTS_ICELAND])
    entry, _ = await setup(hass, options(), fetch, freezer)
    assert entry.runtime_data.last_update_success is False


async def test_new_window_sends_one_notification(hass, freezer):
    entry, notify = await setup(hass, options(), FakeFetch(), freezer)
    assert len(notify) == 3  # one per spot, all share the same fake forecast
    assert all(c.data["title"].startswith("🏄") for c in notify)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(notify) == 3


async def test_restart_does_not_repeat_alert(hass, freezer):
    entry, notify = await setup(hass, options(), FakeFetch(), freezer)
    assert len(notify) == 3
    with patch(f"{MOD}.fetch_hours", FakeFetch()):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert len(notify) == 3


async def test_no_notify_service_still_tracks(hass, freezer):
    opts = options()
    opts.pop("notify_service")
    entry, notify = await setup(hass, opts, FakeFetch(), freezer)
    assert len(notify) == 0
    assert entry.runtime_data.data.best is not None


TRIP_EVENT = {"summary": "Surf + bike – Ericeira", "location": "",
              "start": "2026-12-22", "end": "2026-12-27", "description": ""}


async def _geo_ericeira(session, place):
    return (38.96, -9.41, "Ericeira")


async def _finder(session, trip, lat, lon, **kw):
    return [Spot("trip_ericeira_1", "Praia do Norte", 38.97, -9.42, ("surf",),
                 offshore_from_deg=90, source="trip", trip_id=trip.id)]


async def test_calendar_trip_adds_trip_spots(hass, freezer):
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, finder=_finder, events=[TRIP_EVENT])
    data = entry.runtime_data.data
    assert "trip_ericeira_1" in data.spots
    assert data.spots["trip_ericeira_ride"].spot.activities == ("mtb",)
    assert [t.title for t in data.active_trips] == ["Surf + bike – Ericeira"]


async def test_trip_spots_looked_up_once(hass, freezer):
    calls = []

    async def finder(session, trip, lat, lon, **kw):
        calls.append(trip.id)
        return await _finder(session, trip, lat, lon)

    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, finder=finder, events=[TRIP_EVENT])
    with patch(f"{MOD}.fetch_hours", FakeFetch()), patch(f"{MOD}.find_trip_surf_spots", finder):
        await entry.runtime_data.async_refresh()
    assert len(calls) == 1


async def test_unknown_trip_place_notifies_user(hass, freezer):
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, events=[{**TRIP_EVENT, "summary": "Surf trip – Nowhereville"}])
    assert entry.runtime_data.last_update_success
    notes = hass.states.async_all("persistent_notification")
    from homeassistant.components import persistent_notification
    msgs = [n["message"] for n in persistent_notification._async_get_or_create_notifications(hass).values()]
    assert any("Surf trip – Nowhereville" in m for m in msgs)


async def test_home_alerts_muted_during_trip(hass, freezer):
    on_now = {**TRIP_EVENT, "start": "2026-12-17", "end": "2026-12-27"}
    entry, notify = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                                freezer, geocode=_geo_ericeira, finder=_finder, events=[on_now])
    assert len(notify) == 0


async def test_day_plan_sent_at_plan_time(hass, freezer):
    entry, notify = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                                freezer, geocode=_geo_ericeira, finder=_finder, events=[TRIP_EVENT])
    before = len(notify)
    await hass.config.async_set_time_zone("UTC")
    plan_time = datetime(2026, 12, 21, 19, 0, 0, tzinfo=timezone.utc)  # evening before trip
    freezer.move_to(plan_time)
    with patch(f"{MOD}.fetch_hours", FakeFetch()):
        async_fire_time_changed(hass, plan_time)
        await hass.async_block_till_done()
    plans = [c for c in notify[before:] if "plan" in c.data["title"]]
    assert len(plans) == 1
    assert plans[0].data["title"] == "Ericeira plan · Tue 22 Dec"
