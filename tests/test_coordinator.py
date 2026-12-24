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

from .helpers import FakeFetch, GOOD, MOD, NOW, _finder, _geo_ericeira, TRIP_EVENT, hours_between, make_hours, options, setup

pytestmark = pytest.mark.usefixtures("auto_enable_custom_integrations")
async def test_home_spots_scored(hass, freezer):
    entry, _ = await setup(hass, options(), FakeFetch(), freezer)
    data = entry.runtime_data.data
    assert set(data.spots) == {"thorlakshofn", "grindavik", "sandvik", "straumsvik",
                               "hvalfjordur", "blafjoll", "skalafell", "heidmork", "esja",
                               "ulfarsfell", "hengill"}
    assert "surf" in data.spots["grindavik"].activities
    assert data.best is not None and data.best.peak == 100


async def test_shared_cell_fetched_once(hass, freezer):
    opts = options()
    opts["spots"].append({"id": "grindavik2", "name": "Grindavík 2", "lat": 63.845,
                          "lon": -22.44, "activities": ["surf"]})
    fetch = FakeFetch()
    await setup(hass, opts, fetch, freezer)
    assert len(fetch.calls) == 11  # 12 spots, Grindavík and Grindavík 2 share a cell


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
    # One per spot and activity: 3 surf + 4 trails share the same calm, dry fake forecast.
    titles = [c.data["title"] for c in notify]
    assert sum(t.startswith("🏄") for t in titles) == 3
    assert sum(t.startswith("🚵") for t in titles) == 4
    assert len(titles) == 7
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(notify) == 7


async def test_restart_does_not_repeat_alert(hass, freezer):
    entry, notify = await setup(hass, options(), FakeFetch(), freezer)
    assert len(notify) == 7
    with patch(f"{MOD}.fetch_hours", FakeFetch()):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert len(notify) == 7


async def test_no_notify_service_still_tracks(hass, freezer):
    opts = options()
    opts.pop("notify_service")
    entry, notify = await setup(hass, opts, FakeFetch(), freezer)
    assert len(notify) == 0
    assert entry.runtime_data.data.best is not None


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


# --- review fixes ---

async def test_location_address_falls_back_to_title_place(hass, freezer):
    async def geo(session, place):
        return (38.96, -9.41, "Ericeira") if place == "Ericeira" else None

    event = {**TRIP_EVENT, "location": "Surf House, Rua X 3, Lisboa District"}
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=geo, finder=_finder, events=[event])
    assert "trip_ericeira_1" in entry.runtime_data.data.spots


async def test_spot_lookup_failure_retries_next_hour(hass, freezer):
    from custom_components.conditions_watcher.spot_finder import SpotLookupError
    calls = []

    async def flaky(session, trip, lat, lon, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise SpotLookupError("429")
        return await _finder(session, trip, lat, lon)

    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, finder=flaky, events=[TRIP_EVENT])
    assert "trip_ericeira_1" not in entry.runtime_data.data.spots
    with patch(f"{MOD}.fetch_hours", FakeFetch()), patch(f"{MOD}.find_trip_surf_spots", flaky), \
         patch(f"{MOD}.geocode", _geo_ericeira):
        await entry.runtime_data.async_refresh()
    assert "trip_ericeira_1" in entry.runtime_data.data.spots


async def test_no_surf_spots_found_tells_user(hass, freezer):
    from homeassistant.components import persistent_notification
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, events=[TRIP_EVENT])  # finder -> []
    msgs = [n["message"] for n in persistent_notification._async_get_or_create_notifications(hass).values()]
    assert any("surf spots" in m and "Ericeira" in m for m in msgs)


async def test_timed_event_keeps_last_day(hass, freezer):
    event = {**TRIP_EVENT, "start": "2026-12-25T10:00:00+00:00", "end": "2026-12-27T18:00:00+00:00"}
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, finder=_finder, events=[event])
    trip = entry.runtime_data.data.active_trips[0]
    assert (str(trip.start), str(trip.end)) == ("2026-12-25", "2026-12-27")


async def test_day_plan_uses_trip_local_time(hass, freezer):
    bali = {**TRIP_EVENT, "summary": "Surf trip – Canggu", "start": "2026-12-22", "end": "2026-12-28"}

    async def geo(session, place):
        return (-8.65, 115.13, "Canggu")

    async def finder(session, trip, lat, lon, **kw):
        return [Spot("trip_canggu_1", "Echo Beach", -8.65, 115.12, ("surf",),
                     source="trip", trip_id=trip.id)]

    fetch = FakeFetch(offset=8 * 3600)
    entry, notify = await setup(hass, options(calendar_entity="calendar.family"), fetch,
                                freezer, geocode=geo, finder=finder, events=[bali])
    settle = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)
    freezer.move_to(settle)
    with patch(f"{MOD}.fetch_hours", fetch):
        async_fire_time_changed(hass, settle)  # flush timers due during the jump
        await hass.async_block_till_done()
    before = len(notify)
    for hour in (11, 19):  # 11:00 UTC = 19:00 in Bali; 19:00 UTC = 03:00 in Bali
        t = datetime(2026, 12, 21, hour, 0, 0, tzinfo=timezone.utc)
        freezer.move_to(t)
        with patch(f"{MOD}.fetch_hours", fetch):
            async_fire_time_changed(hass, t)
            await hass.async_block_till_done()
    plans = [c for c in notify[before:] if "plan" in c.data["title"]]
    assert [p.data["title"] for p in plans] == ["Canggu plan · Tue 22 Dec"]


async def test_calendar_outage_keeps_trip(hass, freezer):
    events = [dict(TRIP_EVENT)]
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, finder=_finder, events=events)
    events[:] = ["FAIL"]
    with patch(f"{MOD}.fetch_hours", FakeFetch()):
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
    data = entry.runtime_data.data
    assert [t.title for t in data.active_trips] == ["Surf + bike – Ericeira"]
    assert "trip_ericeira_1" in data.spots
    assert hass.states.get("sensor.trip_ericeira_1_surf_score_now") is not None


async def test_snorkel_trip_and_spot_wiring(hass, freezer):
    seen = []

    async def finder(session, trip, lat, lon, activity="surf", **kw):
        seen.append(activity)
        return [Spot(f"trip_x_{activity}_1", "Beach", 38.97, -9.42, (activity,),
                     source="trip", trip_id=trip.id)]

    opts = options(calendar_entity="calendar.family")
    opts["spots"] = [{"id": "hvalfjordur", "name": "Hvalfjörður", "lat": 64.37, "lon": -21.55,
                      "activities": ["snorkel"], "water": "cold", "sheltered": True}]
    fetch = FakeFetch()
    entry, _ = await setup(hass, opts, fetch, freezer, geocode=_geo_ericeira, finder=finder,
                           events=[{**TRIP_EVENT, "summary": "Surf + dive – Ericeira"}])
    assert sorted(seen) == ["snorkel", "surf"]
    data = entry.runtime_data.data
    assert data.spots["hvalfjordur"].spot.sheltered is True
    assert "snorkel" in data.spots["trip_x_snorkel_1"].activities
    assert all(need_marine for (_, _, need_marine) in fetch.calls)


async def test_spot_fetch_failure_is_logged(hass, freezer, caplog):
    await setup(hass, options(), FakeFetch(fail_cells=[(63.84, -22.43)]), freezer)
    assert "Grindavík" in caplog.text and "boom" in caplog.text


async def test_ski_trip_adds_ski_spot_at_stay(hass, freezer):
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, finder=_finder,
                           events=[{**TRIP_EVENT, "summary": "Ski trip – Chamonix"}])
    spot = entry.runtime_data.data.spots["trip_chamonix_ski"].spot
    assert spot.activities == ("ski",)
