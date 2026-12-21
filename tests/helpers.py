"""Fakes for Home Assistant-level tests."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.conditions_watcher.models import HourInputs

DAY_HOURS_UTC = range(10, 17)


def make_hours(now: datetime, good: set[datetime] | None = None,
               utc_offset: int = 0) -> tuple[list[HourInputs], int]:
    """5 past + 7 forecast days. Daylight 10–16 UTC. Good hours: mellow and calm."""
    good = good or set()
    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(days=5)
    hours = []
    for i in range(12 * 24):
        t = start + timedelta(hours=i)
        ok = t in good
        hours.append(HourInputs(
            time=t, is_daylight=t.hour in DAY_HOURS_UTC,
            swell_height_m=1.5, swell_period_s=11,
            wind_kmh=5 if ok else 25, gust_kmh=8 if ok else 40, wind_from_deg=180,
            precip_mm=0.0, temp_c=8, soil_moisture=0.2))
    return hours, utc_offset


def hours_between(start: datetime, end: datetime) -> set[datetime]:
    out, t = set(), start
    while t < end:
        out.add(t)
        t += timedelta(hours=1)
    return out
