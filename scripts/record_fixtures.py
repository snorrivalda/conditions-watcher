"""Record real API responses as test fixtures. Run once: python scripts/record_fixtures.py tests/fixtures"""
import asyncio
import json
import sys
from pathlib import Path

import aiohttp

FORECAST = "https://api.open-meteo.com/v1/forecast"
MARINE = "https://marine-api.open-meteo.com/v1/marine"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
OVERPASS = "https://overpass-api.de/api/interpreter"
LAT, LON = 63.84, -22.43

FORECAST_PARAMS = {
    "latitude": LAT, "longitude": LON, "past_days": 5, "forecast_days": 7,
    "timezone": "auto", "timeformat": "unixtime", "wind_speed_unit": "kmh",
    "hourly": "precipitation,temperature_2m,wind_speed_10m,wind_gusts_10m,"
              "wind_direction_10m,soil_moisture_0_to_1cm,is_day,cloud_cover,"
              "rain,snowfall,snow_depth,cloud_cover_low",
}
MARINE_PARAMS = {
    "latitude": LAT, "longitude": LON, "past_days": 5, "forecast_days": 7,
    "timezone": "auto", "timeformat": "unixtime", "models": "ncep_gfswave025",
    "hourly": "swell_wave_height,swell_wave_period,wave_height,sea_surface_temperature",
}


async def get(session, url, params):
    async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=60)) as r:
        r.raise_for_status()
        return await r.json(content_type=None)


async def overpass(session, query):
    async with session.post(OVERPASS, data={"data": query},
                            timeout=aiohttp.ClientTimeout(total=90)) as r:
        r.raise_for_status()
        return await r.json(content_type=None)


async def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    async with aiohttp.ClientSession() as s:
        def save(name, data):
            (out / name).write_text(json.dumps(data, ensure_ascii=False))
            print("wrote", name)

        save("forecast_grindavik.json", await get(s, FORECAST, FORECAST_PARAMS))
        marine = await get(s, MARINE, MARINE_PARAMS)
        save("marine_grindavik.json", marine)
        nulled = json.loads(json.dumps(marine))
        for k in ("swell_wave_height", "swell_wave_period", "wave_height", "sea_surface_temperature"):
            nulled["hourly"][k] = [None] * len(nulled["hourly"][k])
        save("marine_all_null.json", nulled)
        save("geocode_ericeira.json", await get(s, GEOCODE, {"name": "Ericeira", "count": 1}))
        save("geocode_empty.json", await get(s, GEOCODE, {"name": "Ericeira, Portugal", "count": 1}))
        if "--overpass" in sys.argv:
            lat, lon = 38.96, -9.41
            save("overpass_surf_ericeira.json", await overpass(s,
                 f'[out:json][timeout:25];nwr["sport"="surfing"](around:30000,{lat},{lon});out center tags;'))
            save("overpass_beaches.json", await overpass(s,
                 f'[out:json][timeout:25];nwr["natural"="beach"](around:30000,{lat},{lon});out center tags;'))
            save("overpass_coastline.json", await overpass(s,
                 f'[out:json][timeout:25];way["natural"="coastline"](around:1000,38.9773,-9.4214);out geom;'))


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
