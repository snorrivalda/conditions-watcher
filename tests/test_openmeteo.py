import json
import re
from datetime import timezone
from pathlib import Path

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.conditions_watcher.openmeteo import OpenMeteoError, fetch_hours, geocode

FIX = Path(__file__).parent / "fixtures"
FORECAST = re.compile(r"^https://api\.open-meteo\.com/v1/forecast.*")
MARINE = re.compile(r"^https://marine-api\.open-meteo\.com/v1/marine.*")
GEO = re.compile(r"^https://geocoding-api\.open-meteo\.com/v1/search.*")


def load(name):
    return json.loads((FIX / name).read_text())


def called_urls(m, pattern):
    return [str(url) for (_, url) in m.requests if pattern.match(str(url))]


async def test_merges_forecast_and_marine():
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        m.get(MARINE, payload=load("marine_grindavik.json"))
        async with aiohttp.ClientSession() as s:
            hours, offset = await fetch_hours(s, 63.84, -22.43, need_marine=True)
    assert len(hours) == 288
    assert offset == 0
    assert hours[0].time.tzinfo == timezone.utc
    assert hours == sorted(hours, key=lambda h: h.time)
    assert sum(h.swell_height_m is not None for h in hours) > 200
    assert sum(h.wind_kmh is not None for h in hours) > 200
    assert any(h.is_daylight for h in hours) and any(not h.is_daylight for h in hours)


async def test_falls_back_to_second_wave_model():
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        m.get(MARINE, payload=load("marine_all_null.json"))
        m.get(MARINE, payload=load("marine_grindavik.json"))
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.84, -22.43, need_marine=True)
        urls = called_urls(m, MARINE)
    assert any(h.swell_height_m is not None for h in hours)
    assert "models=ncep_gfswave025" in urls[0]
    assert "models=ecmwf_wam025" in urls[1]


async def test_all_null_swell_is_no_data():
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        m.get(MARINE, payload=load("marine_all_null.json"), repeat=True)
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.84, -22.43, need_marine=True)
    assert all(h.swell_height_m is None for h in hours)


async def test_no_marine_when_not_needed():
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.84, -22.43, need_marine=False)
        assert called_urls(m, MARINE) == []
    assert len(hours) == 288


async def test_http_error_raises():
    with aioresponses() as m:
        m.get(FORECAST, status=500)
        async with aiohttp.ClientSession() as s:
            with pytest.raises(OpenMeteoError):
                await fetch_hours(s, 63.84, -22.43, need_marine=False)


async def test_malformed_json_raises():
    with aioresponses() as m:
        m.get(FORECAST, payload={"nope": 1})
        async with aiohttp.ClientSession() as s:
            with pytest.raises(OpenMeteoError):
                await fetch_hours(s, 63.84, -22.43, need_marine=False)


async def test_geocode_retries_without_country():
    with aioresponses() as m:
        m.get(GEO, payload=load("geocode_empty.json"))
        m.get(GEO, payload=load("geocode_ericeira.json"))
        async with aiohttp.ClientSession() as s:
            lat, lon, name = await geocode(s, "Ericeira, Portugal")
    assert (round(lat, 2), round(lon, 2), name) == (38.96, -9.42, "Ericeira")


async def test_geocode_unknown_returns_none():
    with aioresponses() as m:
        m.get(GEO, payload=load("geocode_empty.json"), repeat=True)
        async with aiohttp.ClientSession() as s:
            assert await geocode(s, "Nowhere, Atlantis") is None


async def test_geocode_full_address_tries_each_part():
    empty = load("geocode_empty.json")
    with aioresponses() as m:
        m.get(GEO, payload=empty)   # full string
        m.get(GEO, payload=empty)   # "Rua do Mar 5"
        m.get(GEO, payload=load("geocode_ericeira.json"))  # "Ericeira"
        async with aiohttp.ClientSession() as s:
            result = await geocode(s, "Rua do Mar 5, Ericeira, Portugal")
    assert result[2] == "Ericeira"


# --- review fixes: geocoding (I2) and daylight edge (M3) ---

COUNTRY = {"results": [{"name": "Portugal", "latitude": 39.69, "longitude": -8.13,
                        "feature_code": "PCLI"}]}


async def test_geocode_rejects_country_centroid():
    empty = load("geocode_empty.json")
    with aioresponses() as m:
        m.get(GEO, payload=empty)
        m.get(GEO, payload=empty)
        m.get(GEO, payload=COUNTRY)
        async with aiohttp.ClientSession() as s:
            assert await geocode(s, "Surf House, Portugal") is None


async def test_geocode_strips_postcode():
    empty = load("geocode_empty.json")
    with aioresponses() as m:
        m.get(GEO, payload=empty)   # whole string
        m.get(GEO, payload=empty)   # "R. Prudêncio 3"
        m.get(GEO, payload=load("geocode_ericeira.json"))  # "Ericeira" (postcode stripped)
        async with aiohttp.ClientSession() as s:
            result = await geocode(s, "R. Prudêncio 3, 2655-344 Ericeira, Portugal")
        urls = [str(u) for (_, u) in m.requests]
    assert result[2] == "Ericeira"
    assert any("name=Ericeira&" in u or u.endswith("name=Ericeira") for u in urls)


async def test_last_lit_hour_before_dark_is_not_daylight():
    data = load("forecast_grindavik.json")
    flags = data["hourly"]["is_day"]
    last_lit = max(i for i in range(len(flags) - 1) if flags[i] == 1 and flags[i + 1] == 0)
    with aioresponses() as m:
        m.get(FORECAST, payload=data)
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.84, -22.43, need_marine=False)
    assert hours[last_lit].is_daylight is False
    assert hours[last_lit - 1].is_daylight is True


async def test_snorkel_inputs_present():
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        m.get(MARINE, payload=load("marine_grindavik.json"))
        m.get(MARINE, payload=load("marine_sst.json"))
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.84, -22.43, need_marine=True)
    assert sum(h.cloud_pct is not None for h in hours) > 200
    assert sum(h.wave_height_m is not None for h in hours) > 200
    assert sum(h.sea_temp_c is not None for h in hours) > 200


async def test_sea_temp_failure_is_harmless():
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        m.get(MARINE, payload=load("marine_grindavik.json"))
        m.get(MARINE, status=500)
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.84, -22.43, need_marine=True)
    assert all(h.sea_temp_c is None for h in hours)
    assert any(h.wave_height_m is not None for h in hours)


async def test_retries_once_on_server_error():
    with aioresponses() as m, patch_sleep():
        m.get(FORECAST, status=503)
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.84, -22.43, need_marine=False)
    assert len(hours) == 288


async def test_all_zero_waves_mean_no_data():
    marine = load("marine_grindavik.json")
    n = len(marine["hourly"]["time"])
    marine["hourly"]["wave_height"] = [0.0] * n
    marine["hourly"]["swell_wave_height"] = [0.0] * n
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        m.get(MARINE, payload=marine, repeat=True)
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 64.04, -22.04, need_marine=True)
    assert all(h.wave_height_m is None and h.swell_height_m is None for h in hours)


def patch_sleep():
    from unittest.mock import patch
    return patch("custom_components.conditions_watcher.openmeteo.RETRY_DELAY_S", 0)


async def test_ski_inputs_present():
    with aioresponses() as m:
        m.get(FORECAST, payload=load("forecast_grindavik.json"))
        async with aiohttp.ClientSession() as s:
            hours, _ = await fetch_hours(s, 63.98, -21.66, need_marine=False)
    for attr in ("rain_mm", "snowfall_cm", "snow_depth_m", "cloud_low_pct"):
        assert sum(getattr(h, attr) is not None for h in hours) > 200, attr
