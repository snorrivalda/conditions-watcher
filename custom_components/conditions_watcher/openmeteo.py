"""Open-Meteo forecast, marine and geocoding client (free, no API key)."""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Any

import aiohttp

from .models import HourInputs

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
WAVE_MODELS = ("ncep_gfswave025", "ecmwf_wam025")
TIMEOUT = aiohttp.ClientTimeout(total=20)

FORECAST_VARS = ("precipitation,temperature_2m,wind_speed_10m,wind_gusts_10m,"
                 "wind_direction_10m,soil_moisture_0_to_1cm,is_day")
MARINE_VARS = "swell_wave_height,swell_wave_period,swell_wave_direction"


# Countries, states and continents are too big to be "where you're staying".
_TOO_BROAD = ("PCL", "ADM1", "CONT", "RGN")
_POSTCODE = re.compile(r"^\s*[A-Z]{0,2}-?\d[\d\- ]*\s+")


class OpenMeteoError(Exception):
    """The forecast couldn't be fetched or understood."""


def _common(lat: float, lon: float) -> dict[str, Any]:
    return {"latitude": round(lat, 4), "longitude": round(lon, 4), "past_days": 5,
            "forecast_days": 7, "timezone": "auto", "timeformat": "unixtime"}


async def _get_json(session: aiohttp.ClientSession, url: str, params: dict) -> dict:
    try:
        async with session.get(url, params=params, timeout=TIMEOUT) as resp:
            if resp.status != 200:
                raise OpenMeteoError(f"{url} returned HTTP {resp.status}")
            return await resp.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
        raise OpenMeteoError(f"{url} failed: {err}") from err


def _hourly(data: dict, keys: list[str]) -> dict[str, list]:
    try:
        hourly = data["hourly"]
        times = hourly["time"]
        return {"time": times, **{k: hourly[k] for k in keys}}
    except (KeyError, TypeError) as err:
        raise OpenMeteoError(f"unexpected response shape: missing {err}") from err


async def _fetch_marine(session, lat, lon) -> dict[int, tuple]:
    keys = ["swell_wave_height", "swell_wave_period", "swell_wave_direction"]
    for model in WAVE_MODELS:
        data = await _get_json(session, MARINE_URL,
                               {**_common(lat, lon), "hourly": MARINE_VARS, "models": model})
        h = _hourly(data, keys)
        if any(v is not None for v in h["swell_wave_height"]):
            return {t: (h[keys[0]][i], h[keys[1]][i]) for i, t in enumerate(h["time"])}
    return {}


async def fetch_hours(session: aiohttp.ClientSession, lat: float, lon: float,
                      need_marine: bool) -> tuple[list[HourInputs], int]:
    """Hourly inputs for 5 past + 7 forecast days, UTC-sorted, plus the local UTC offset."""
    keys = ["precipitation", "temperature_2m", "wind_speed_10m", "wind_gusts_10m",
            "wind_direction_10m", "soil_moisture_0_to_1cm", "is_day"]
    data = await _get_json(session, FORECAST_URL, {**_common(lat, lon),
                           "hourly": FORECAST_VARS, "wind_speed_unit": "kmh"})
    h = _hourly(data, keys)
    marine = await _fetch_marine(session, lat, lon) if need_marine else {}

    hours = []
    for i, t in enumerate(h["time"]):
        swell = marine.get(t, (None, None))
        hours.append(HourInputs(
            time=datetime.fromtimestamp(t, tz=timezone.utc),
            # is_day describes the top of the hour; require the next hour lit too,
            # so the hour the sun sets in doesn't count as daylight.
            is_daylight=h["is_day"][i] == 1 and i + 1 < len(h["time"]) and h["is_day"][i + 1] == 1,
            swell_height_m=swell[0], swell_period_s=swell[1],
            wind_kmh=h["wind_speed_10m"][i], gust_kmh=h["wind_gusts_10m"][i],
            wind_from_deg=h["wind_direction_10m"][i], precip_mm=h["precipitation"][i],
            temp_c=h["temperature_2m"][i], soil_moisture=h["soil_moisture_0_to_1cm"][i],
        ))
    hours.sort(key=lambda x: x.time)
    return hours, int(data.get("utc_offset_seconds", 0))


async def geocode(session: aiohttp.ClientSession,
                  place: str) -> tuple[float, float, str] | None:
    """Coordinates for a place name or address.

    Tries the whole text, then each comma-separated part in order, so both
    "Ericeira, Portugal" and "Rua do Mar 5, Ericeira, Portugal" resolve.
    """
    candidates = [place.strip()]
    if "," in place:
        candidates += [_POSTCODE.sub("", part).strip() for part in place.split(",")]
    tried: set[str] = set()
    for name in candidates:
        if not name or name in tried:
            continue
        tried.add(name)
        data = await _get_json(session, GEOCODE_URL,
                               {"name": name, "count": 1, "language": "en", "format": "json"})
        results = [r for r in data.get("results") or []
                   if not str(r.get("feature_code", "")).startswith(_TOO_BROAD)]
        if results:
            r = results[0]
            return float(r["latitude"]), float(r["longitude"]), r.get("name", name)
    return None
