from datetime import datetime, timedelta, timezone

from custom_components.conditions_watcher.models import HourInputs, Spot
from custom_components.conditions_watcher.scoring import ACTIVITIES
from custom_components.conditions_watcher.settings import Settings

SPOT = Spot(id="grindavik", name="Grindavík", lat=63.84, lon=-22.43,
            activities=("surf",), offshore_from_deg=0)
T0 = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
SURF = ACTIVITIES["surf"]


def hour(i=0, **kw):
    base = dict(time=T0 + timedelta(hours=i), is_daylight=True, swell_height_m=1.5,
                swell_period_s=11, wind_kmh=5, gust_kmh=8, wind_from_deg=180)
    base.update(kw)
    return HourInputs(**base)


def score(**kw):
    return SURF.score_hours([hour(**kw)], SPOT, Settings())[0]


def test_perfect_hour_scores_100():
    s = score()
    assert s.score == 100
    assert "calm" in s.reasons


def test_light_offshore_wraps_around_north():
    assert score(wind_from_deg=350, wind_kmh=15).score == 100
    assert score(wind_from_deg=20, wind_kmh=15).score == 100
    assert score(wind_from_deg=350, wind_kmh=18).score == 85


def test_onshore_kills_window():
    s = score(wind_from_deg=180, wind_kmh=12)
    assert s.score == 0
    assert s.reasons == ("onshore 12 km/h",)


def test_cross_shore():
    s = score(wind_from_deg=90, wind_kmh=12)
    assert s.score == 0
    assert s.reasons == ("cross-shore 12 km/h",)


def test_height_edges():
    assert score(swell_height_m=0.9).reasons == ("too small",)
    assert score(swell_height_m=0.9).score == 0
    assert score(swell_height_m=2.1).reasons == ("too big",)
    assert score(swell_height_m=1.1).score == 80


def test_short_period():
    s = score(swell_period_s=7)
    assert (s.score, s.reasons) == (0, ("short-period wind swell",))
    assert score(swell_period_s=9).score == 80


def test_dark_hour():
    s = score(is_daylight=False)
    assert (s.score, s.reasons) == (0, ("dark",))


def test_null_inputs_score_zero_without_crash():
    hours = [hour(0), hour(1, wind_kmh=None), hour(2)]
    scores = SURF.score_hours(hours, SPOT, Settings())
    assert [s.score for s in scores] == [100, 0, 100]
    assert scores[1].reasons == ("no data",)


def test_no_offshore_set_means_only_calm_is_ok():
    spot = Spot(id="x", name="X", lat=0, lon=0, activities=("surf",))
    s = SURF.score_hours([hour(wind_kmh=12, wind_from_deg=0)], spot, Settings())[0]
    assert (s.score, s.reasons) == (0, ("windy 12 km/h",))


def test_settings_from_options_override():
    s = Settings.from_options({"surf": {"swell_max_m": 2.5}})
    assert s.surf.swell_max_m == 2.5
    assert s.surf.swell_min_m == 1.0


def test_describe():
    assert SURF.describe(hour(wind_from_deg=0, wind_kmh=12), SPOT, []) == \
        "1.5 m @ 11 s, light offshore 12 km/h"
    assert SURF.describe(hour(), SPOT, []) == "1.5 m @ 11 s, calm"
