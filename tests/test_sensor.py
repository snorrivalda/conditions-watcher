from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.helpers import entity_registry as er

from .helpers import (MOD, NOW, TRIP_EVENT, FakeFetch, _finder, _geo_ericeira,
                      hours_between, options, setup)

pytestmark = pytest.mark.usefixtures("auto_enable_custom_integrations")
SPOT_SENSORS = [f"sensor.{s}_{a}_{k}"
                for s, a in [("thorlakshofn", "surf"), ("grindavik", "surf"), ("sandvik", "surf"),
                             ("grindavik", "snorkel"), ("straumsvik", "snorkel"),
                             ("hvalfjordur", "snorkel"), ("blafjoll", "ski"),
                             ("skalafell", "ski"), ("heidmork", "mtb"), ("esja", "mtb"),
                             ("ulfarsfell", "mtb"), ("hengill", "mtb")]
                for k in ("score_now", "next_good_window")]


async def test_entities_created_per_spot_activity(hass, freezer):
    await setup(hass, options(), FakeFetch(), freezer)
    ids = {s.entity_id for s in hass.states.async_all("sensor")}
    assert ids == set(SPOT_SENSORS) | {"sensor.conditions_best_next"}


async def test_score_now_skips_to_daylight(hass, freezer):
    morning = hours_between(NOW + timedelta(hours=1), NOW + timedelta(hours=3))  # 10–12 UTC
    await setup(hass, options(), FakeFetch(good=morning), freezer)  # NOW is 09:00, dark
    state = hass.states.get("sensor.grindavik_surf_score_now")
    assert state.state == "100"
    assert state.attributes["swell_m"] == 1.5
    assert state.attributes["forecast"][0]["s"] == 0  # 09:00 is dark


async def test_next_window_text_local_time(hass, freezer):
    await setup(hass, options(), FakeFetch(), freezer)
    state = hass.states.get("sensor.grindavik_surf_next_good_window")
    assert state.state == "Sat 11–14 · 100"
    assert state.attributes["peak"] == 100
    assert state.attributes["summary"].startswith("1.5 m @ 11 s")
    best = hass.states.get("sensor.conditions_best_next")
    assert best.state.endswith("Sat 11–14 · 100")
    assert best.state.startswith("🏄 ")


async def test_no_window_text(hass, freezer):
    await setup(hass, options(), FakeFetch(good=set()), freezer)
    assert hass.states.get("sensor.grindavik_surf_next_good_window").state == "None in 7 days"
    assert hass.states.get("sensor.conditions_best_next").state == "None in 7 days"


async def test_unavailable_on_spot_error(hass, freezer):
    await setup(hass, options(), FakeFetch(fail_cells=[(63.84, -22.43)]), freezer)
    assert hass.states.get("sensor.grindavik_surf_score_now").state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.sandvik_surf_score_now").state != STATE_UNAVAILABLE


async def test_trip_entities_added_and_removed(hass, freezer):
    events = [dict(TRIP_EVENT)]
    entry, _ = await setup(hass, options(calendar_entity="calendar.family"), FakeFetch(),
                           freezer, geocode=_geo_ericeira, finder=_finder, events=events)
    assert hass.states.get("sensor.trip_ericeira_1_surf_score_now") is not None
    assert hass.states.get("sensor.trip_ericeira_ride_mtb_next_good_window") is not None
    events.clear()
    with patch(f"{MOD}.fetch_hours", FakeFetch()):
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
    reg = er.async_get(hass)
    assert reg.async_get("sensor.trip_ericeira_1_surf_score_now") is None
    assert hass.states.get("sensor.trip_ericeira_1_surf_score_now") is None


async def test_removed_spot_entities_cleaned_up_after_reload(hass, freezer):
    entry, _ = await setup(hass, options(), FakeFetch(), freezer)
    opts = dict(entry.options)
    opts["spots"] = [s for s in opts["spots"] if s["id"] != "sandvik"]
    with patch(f"{MOD}.fetch_hours", FakeFetch()):
        hass.config_entries.async_update_entry(entry, options=opts)
        await hass.async_block_till_done()
    reg = er.async_get(hass)
    assert reg.async_get("sensor.sandvik_surf_score_now") is None
    assert reg.async_get("sensor.grindavik_surf_score_now") is not None
    assert reg.async_get("sensor.conditions_best_next") is not None


def test_forecast_attribute_not_recorded():
    from custom_components.conditions_watcher.sensor import ScoreNowSensor
    assert {"forecast", "reasons"} <= ScoreNowSensor._unrecorded_attributes


async def test_snorkel_sensor_icon_and_attributes(hass, freezer):
    await setup(hass, options(), FakeFetch(), freezer)
    state = hass.states.get("sensor.hvalfjordur_snorkel_score_now")
    assert state.attributes["icon"] == "mdi:diving-snorkel"
    for key in ("wave_m", "cloud_pct", "sea_temp_c"):
        assert key in state.attributes


async def test_ski_sensor_icon_and_attributes(hass, freezer):
    await setup(hass, options(), FakeFetch(), freezer)
    state = hass.states.get("sensor.blafjoll_ski_score_now")
    assert state.attributes["icon"] == "mdi:ski"
    for key in ("snow_depth_cm", "fresh_snow_cm", "cloud_low_pct"):
        assert key in state.attributes
