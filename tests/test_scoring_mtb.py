from datetime import datetime, timedelta, timezone

from custom_components.conditions_watcher.models import HourInputs, Spot
from custom_components.conditions_watcher.scoring import ACTIVITIES
from custom_components.conditions_watcher.scoring.mtb import rain_lookback
from custom_components.conditions_watcher.settings import Settings

NOW = datetime(2027, 2, 3, 12, tzinfo=timezone.utc)
MTB = ACTIVITIES["mtb"]


def spot(drying="normal"):
    return Spot(id="hengill", name="Hengill", lat=64.0, lon=-21.3,
                activities=("mtb",), drying=drying)


def series(rain_by_hours_ago=None, n_hours=6 * 24, **last):
    """Hourly inputs ending at NOW; rain_by_hours_ago maps k -> mm for the hour k hours ago."""
    rain = rain_by_hours_ago or {}
    hours = []
    for k in range(n_hours - 1, -1, -1):
        hours.append(HourInputs(
            time=NOW - timedelta(hours=k), is_daylight=True, wind_kmh=10, gust_kmh=18,
            wind_from_deg=0, precip_mm=rain.get(k, 0.0), temp_c=8, soil_moisture=0.2))
    if last:
        hours[-1] = HourInputs(**{**hours[-1].__dict__, **last})
    return hours


def last_score(hours, drying="normal"):
    return MTB.score_hours(hours, spot(drying), Settings())[-1]


def spread(mm, from_ago, to_ago):
    n = to_ago - from_ago + 1
    return {k: mm / n for k in range(from_ago, to_ago + 1)}


def test_dry_week_scores_100():
    assert last_score(series()).score == 100


def test_wet_trails_normal_drying():
    s = last_score(series(spread(6, 1, 48)))
    assert (s.score, s.reasons) == (0, ("trails wet: 6 mm in 48h",))


def test_same_rain_fast_drying_ok():
    assert last_score(series(spread(6, 30, 48)), drying="fast").score == 100


def test_partial_dryness():
    assert last_score(series(spread(3.5, 1, 48))).score == 75


def test_recent_downpour():
    s = last_score(series({60: 5.0}))
    assert (s.score, s.reasons) == (0, ("downpour 60h ago",))


def test_raining_now():
    s = last_score(series(precip_mm=0.5))
    assert (s.score, s.reasons) == (0, ("raining",))


def test_wind_cutoff_and_gusts():
    assert last_score(series(wind_kmh=31)).score == 0
    assert last_score(series(wind_kmh=25, gust_kmh=20)).score == 75
    assert last_score(series(wind_kmh=10, gust_kmh=40)).score == 70


def test_temperature_extremes():
    assert last_score(series(temp_c=1)).reasons == ("too cold",)
    assert last_score(series(temp_c=33)).reasons == ("too hot",)


def test_saturated_ground():
    s = last_score(series(soil_moisture=0.45))
    assert s.score == 60
    assert "ground saturated" in s.reasons


def test_missing_lookback_is_no_data():
    s = last_score(series(n_hours=10))
    assert (s.score, s.reasons) == (0, ("no data",))


def test_dark_hour():
    assert last_score(series(is_daylight=False)).reasons == ("dark",)


def test_rain_lookback_sum():
    hours = series(spread(6, 1, 48))
    assert round(rain_lookback(hours, len(hours) - 1, 48), 6) == 6
    assert rain_lookback(hours, 5, 48) is None


def test_describe():
    hours = series(spread(2, 1, 48))
    assert MTB.describe(hours[-1], spot(), hours) == "trails dry (2 mm/48h), wind 10 km/h"
