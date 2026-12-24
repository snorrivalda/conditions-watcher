from datetime import datetime, timedelta, timezone

from custom_components.conditions_watcher.models import HourInputs, Spot
from custom_components.conditions_watcher.scoring import ACTIVITIES
from custom_components.conditions_watcher.settings import Settings

NOW = datetime(2027, 2, 10, 13, tzinfo=timezone.utc)
SKI = ACTIVITIES["ski"]
SPOT = Spot(id="blafjoll", name="Bláfjöll", lat=63.983, lon=-21.656, activities=("ski",))


def series(n=60, snow_ago=None, **last):
    snow_ago = snow_ago or {}
    base = dict(is_daylight=True, wind_kmh=10, gust_kmh=18, wind_from_deg=0, precip_mm=0.0,
                rain_mm=0.0, temp_c=-5, cloud_low_pct=10, snow_depth_m=0.6)
    hours = [HourInputs(time=NOW - timedelta(hours=k), snowfall_cm=snow_ago.get(k, 0.0), **base)
             for k in range(n - 1, -1, -1)]
    hours[-1] = HourInputs(**{**hours[-1].__dict__, **last})
    return hours


def last(hours):
    return SKI.score_hours(hours, SPOT, Settings())[-1]


def test_clear_calm_day_without_fresh_snow_is_85():
    s = last(series())
    assert s.score == 85
    assert "no fresh snow" in s.reasons


def test_powder_day_is_100():
    s = last(series(snow_ago={10: 3.0, 20: 4.0}))
    assert s.score == 100
    assert "powder: 7 cm fresh" in s.reasons


def test_lifts_closed_in_strong_wind():
    s = last(series(wind_kmh=42))
    assert (s.score, s.reasons) == (0, ("lifts likely closed: wind 42 km/h",))


def test_windy_and_gusty():
    assert last(series(wind_kmh=32.5)).score == 64  # 0.75 * 0.85
    assert last(series(gust_kmh=45)).score == 60    # 0.7 * 0.85


def test_flat_light():
    s = last(series(cloud_low_pct=90))
    assert s.score == 51
    assert "flat light" in s.reasons


def test_rain_slush_and_thin_snow():
    assert last(series(rain_mm=0.5)).reasons == ("raining",)
    assert last(series(temp_c=4)).reasons == ("slushy",)
    assert last(series(snow_depth_m=0.1)).reasons == ("not enough snow",)


def test_very_cold_and_snowing():
    assert last(series(temp_c=-18)).score == 60
    assert last(series(snowfall_cm=2.0)).score == 68


def test_dark_and_missing():
    assert last(series(is_daylight=False)).reasons == ("dark",)
    assert last(series(snow_depth_m=None)).reasons == ("no data",)


def test_describe_reminds_to_check_resort():
    hours = series(snow_ago={10: 6.0})
    assert SKI.describe(hours[-1], SPOT, hours) == \
        "6 cm fresh, wind 10 km/h, clear, -5 °C · check the resort is open"
