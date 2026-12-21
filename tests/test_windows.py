from datetime import datetime, timedelta, timezone

from custom_components.conditions_watcher.models import HourInputs, HourScore, Spot
from custom_components.conditions_watcher.settings import WindowSettings
from custom_components.conditions_watcher.windows import find_good_windows, next_window

T9 = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 21, 10, 30, tzinfo=timezone.utc)
SPOT = Spot(id="s", name="S", lat=0, lon=0, activities=("surf",))


class Stub:
    key = "surf"
    emoji = "🏄"
    label = "surf"

    def describe(self, hour, spot, hours):
        return "stub"


def at(h):
    return T9 + timedelta(hours=h)


def run(values, start=0, now=NOW, settings=WindowSettings()):
    scores = [HourScore(at(start + i), v, ()) for i, v in enumerate(values)]
    inputs = [HourInputs(time=s.time, is_daylight=True) for s in scores]
    return find_good_windows(scores, inputs, SPOT, Stub(), settings, now)


def test_run_of_three_is_one_window():
    ws = run([0, 80, 90, 75, 0])
    assert len(ws) == 1
    w = ws[0]
    assert (w.start, w.end, w.peak, w.summary) == (at(1), at(4), 90, "stub")
    assert (w.spot_id, w.activity) == ("s", "surf")


def test_single_hour_ignored():
    assert run([0, 95, 0]) == []


def test_gap_splits_windows():
    assert len(run([80, 80, 0, 80, 80], start=2)) == 2


def test_ongoing_window_is_next():
    ws = run([80, 80, 80])  # 09:00–12:00, now 10:30
    assert next_window(ws, NOW) == ws[0]


def test_past_window_dropped():
    assert run([80, 80, 0], start=-3) == []  # 06:00–08:00


def test_window_at_forecast_end():
    ws = run([0, 0, 75, 75], start=1)
    assert ws[0].end == at(5)


def test_threshold_from_settings():
    ws = run([80, 90, 90], settings=WindowSettings(threshold=85))
    assert ws[0].start == at(1)


def test_next_window_none():
    assert next_window([], NOW) is None
