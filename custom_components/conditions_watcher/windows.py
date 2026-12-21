"""Turn hourly scores into good windows."""
from __future__ import annotations

from datetime import datetime, timedelta

from .models import HourInputs, HourScore, Spot, Window
from .scoring.base import Activity
from .settings import WindowSettings

HOUR = timedelta(hours=1)


def find_good_windows(scores: list[HourScore], inputs: list[HourInputs], spot: Spot,
                      activity: Activity, settings: WindowSettings,
                      now: datetime) -> list[Window]:
    """Runs of consecutive hours at or above the threshold, still relevant at `now`."""
    by_time = {h.time: h for h in inputs}
    windows: list[Window] = []
    run: list[HourScore] = []

    def close() -> None:
        if len(run) >= settings.min_hours:
            end = run[-1].time + HOUR
            if end > now:
                peak = max(run, key=lambda s: s.score)
                summary = activity.describe(by_time[peak.time], spot, inputs) \
                    if peak.time in by_time else ""
                windows.append(Window(spot.id, activity.key, run[0].time, end,
                                      peak.score, summary))
        run.clear()

    for s in scores:
        if s.score >= settings.threshold and (not run or s.time - run[-1].time == HOUR):
            run.append(s)
        else:
            close()
            if s.score >= settings.threshold:
                run.append(s)
    close()
    return windows


def next_window(windows: list[Window], now: datetime) -> Window | None:
    """The earliest window that hasn't ended yet (an ongoing one counts)."""
    upcoming = [w for w in windows if w.end > now]
    return min(upcoming, key=lambda w: w.start) if upcoming else None
