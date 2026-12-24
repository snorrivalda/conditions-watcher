from datetime import datetime, timedelta, timezone

from custom_components.conditions_watcher.models import HourInputs, Spot
from custom_components.conditions_watcher.scoring import ACTIVITIES
from custom_components.conditions_watcher.settings import Settings

NOW = datetime(2027, 7, 10, 13, tzinfo=timezone.utc)
SNORKEL = ACTIVITIES["snorkel"]


def spot(water="warm", sheltered=False):
    return Spot(id="s", name="S", lat=0, lon=0, activities=("snorkel",),
                water=water, sheltered=sheltered)


def series(n=72, rain_ago=None, **last):
    """Calm sunny hours ending at NOW; rain_ago maps hours-ago -> mm."""
    rain_ago = rain_ago or {}
    base = dict(is_daylight=True, wave_height_m=0.2, wind_kmh=5, gust_kmh=8,
                wind_from_deg=0, precip_mm=0.0, temp_c=26, cloud_pct=10, sea_temp_c=24)
    hours = [HourInputs(time=NOW - timedelta(hours=k), **{**base, "precip_mm": rain_ago.get(k, 0.0)})
             for k in range(n - 1, -1, -1)]
    hours[-1] = HourInputs(**{**hours[-1].__dict__, **last})
    return hours


def last(hours, sp=None):
    return SNORKEL.score_hours(hours, sp or spot(), Settings())[-1]


# --- warm water (trips) ---

def test_warm_calm_sunny_is_100():
    assert last(series()).score == 100


def test_warm_too_cold_air():
    s = last(series(temp_c=20))
    assert (s.score, s.reasons) == (0, ("too cold",))


def test_warm_waves_and_wind_limits():
    assert last(series(wave_height_m=0.6)).reasons == ("waves 0.6 m",)
    assert last(series(wind_kmh=16)).reasons == ("windy 16 km/h",)
    assert last(series(gust_kmh=26)).reasons == ("gusts 26 km/h",)


def test_warm_overcast_lowers_but_allows():
    s = last(series(cloud_pct=90))
    assert s.score == 70
    assert "overcast" in s.reasons


def test_warm_choppy_side():
    assert last(series(wave_height_m=0.5)).score == 80


def test_raining_and_dark():
    assert last(series(precip_mm=1.0)).reasons == ("raining",)
    assert last(series(is_daylight=False)).reasons == ("dark",)


def test_missing_data():
    assert last(series(cloud_pct=None)).reasons == ("no data",)
    assert last(series(wave_height_m=None)).reasons == ("no data",)


# --- cold water (home: perfect only) ---

def cold(**kw):
    return last(series(**{"temp_c": 11, **kw}), spot("cold"))


def test_cold_perfect_day_is_100():
    assert cold().score == 100


def test_cold_air_minimum():
    assert cold(temp_c=4).reasons == ("too cold",)


def test_cold_waves_strict():
    assert cold(wave_height_m=0.35).reasons == ("waves 0.35 m",)


def test_cold_wind_strict():
    assert cold(wind_kmh=13).reasons == ("windy 13 km/h",)
    assert cold(wind_kmh=10).score == 70


def test_cold_needs_sun():
    assert cold(cloud_pct=65).reasons == ("overcast",)
    assert cold(cloud_pct=45).score == 70


def test_cold_two_small_flaws_fall_below_70():
    assert cold(wind_kmh=10, cloud_pct=40).score < 70


def test_cold_runoff_after_rain():
    s = last(series(temp_c=11, rain_ago={5: 3.0, 20: 3.0}), spot("cold"))
    assert (s.score, s.reasons) == (0, ("murky: 6 mm rain in 48h",))


def test_sheltered_ignores_wave_forecast():
    s = last(series(temp_c=11, wave_height_m=None), spot("cold", sheltered=True))
    assert s.score == 100


def test_describe():
    hours = series()
    assert SNORKEL.describe(hours[-1], spot(), hours) == "flat 0.2 m, wind 5 km/h, 10% cloud, sea 24 °C"
    assert SNORKEL.describe(hours[-1], spot(sheltered=True), hours) == "wind 5 km/h, 10% cloud, sea 24 °C"
