"""Decide when to ping, and write the ping text."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from .const import ALERT_IMPROVE_BY, ALERT_LOOKAHEAD_H
from .models import Spot, Trip, Window
from .scoring import ACTIVITIES
from .trips import trip_label

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class SentAlert:
    spot_id: str
    activity: str
    start: datetime
    end: datetime
    peak: int
    misses: int = 0  # consecutive refreshes the window was missing from

    def to_dict(self) -> dict:
        return {"spot_id": self.spot_id, "activity": self.activity,
                "start": self.start.isoformat(), "end": self.end.isoformat(),
                "peak": self.peak, "misses": self.misses}

    @classmethod
    def from_dict(cls, d: dict) -> SentAlert:
        return cls(d["spot_id"], d["activity"], datetime.fromisoformat(d["start"]),
                   datetime.fromisoformat(d["end"]), int(d["peak"]), int(d.get("misses", 0)))


@dataclass(frozen=True)
class AlertEvent:
    kind: Literal["new", "improved", "cancelled"]
    window: Window | None
    sent: SentAlert


CANCEL_AFTER_MISSES = 2


def _overlaps(w: Window, s: SentAlert) -> bool:
    return (w.spot_id, w.activity) == (s.spot_id, s.activity) and w.start < s.end and s.start < w.end


class AlertTracker:
    """Remembers what was pinged so each window pings once (plus better/cancelled)."""

    def __init__(self, sent: list[SentAlert]):
        self._sent = list(sent)

    @property
    def sent(self) -> list[SentAlert]:
        return list(self._sent)

    def update(self, windows: list[Window], now: datetime,
               lookahead_h: int = ALERT_LOOKAHEAD_H,
               improve_by: int = ALERT_IMPROVE_BY) -> list[AlertEvent]:
        events: list[AlertEvent] = []
        horizon = now + timedelta(hours=lookahead_h)
        kept: list[SentAlert] = []
        matched: set[int] = set()

        for s in self._sent:
            if s.end <= now:
                continue  # over; forget quietly
            match = next((i for i, w in enumerate(windows)
                          if i not in matched and _overlaps(w, s)), None)
            if match is None:
                if s.start > now and s.misses + 1 >= CANCEL_AFTER_MISSES:
                    events.append(AlertEvent("cancelled", None, s))
                    continue
                # Ongoing, or missing for the first time: likely a forecast wobble.
                kept.append(replace(s, misses=s.misses + 1))
                continue
            matched.add(match)
            w = windows[match]
            updated = replace(s, start=w.start, end=w.end, misses=0)
            if w.peak >= s.peak + improve_by:
                updated = replace(updated, peak=w.peak)
                events.append(AlertEvent("improved", w, updated))
            kept.append(updated)

        for i, w in enumerate(windows):
            if i in matched or w.end <= now or w.start >= horizon:
                continue
            if any(_overlaps(w, s) for s in self._sent):
                continue  # part of a window already pinged (e.g. it split in two)
            s = SentAlert(w.spot_id, w.activity, w.start, w.end, w.peak)
            kept.append(s)
            events.append(AlertEvent("new", w, s))

        self._sent = kept
        return events


def _local(t: datetime, spot: Spot) -> datetime:
    return t.astimezone(timezone(timedelta(seconds=spot.utc_offset_s)))


def _span(start: datetime, end: datetime, spot: Spot, minutes: bool = False) -> str:
    a, b = _local(start, spot), _local(end, spot)
    fmt = "%H:%M" if minutes else "%H"
    return f"{a.strftime(fmt)}–{b.strftime(fmt)}"


def window_short(window: Window, spot: Spot) -> str:
    """e.g. "Sat 11–14", in the spot's local time."""
    day = DAYS[_local(window.start, spot).weekday()]
    return f"{day} {_span(window.start, window.end, spot)}"


def format_window_alert(event: AlertEvent, spot: Spot) -> tuple[str, str]:
    s = event.sent
    emoji = ACTIVITIES[s.activity].emoji if s.activity in ACTIVITIES else ""
    day = DAYS[_local(s.start, spot).weekday()]
    short = f"{day} {_span(s.start, s.end, spot)}"
    if event.kind == "cancelled":
        return (f"❌ {spot.name}: {short} is off",
                f"The {ACTIVITIES[s.activity].label} window {day} "
                f"{_span(s.start, s.end, spot, True)} has dropped out of the forecast.")
    w = event.window
    title = f"{emoji} {spot.name}: {short}"
    if event.kind == "improved":
        title = "⬆️ " + title
    message = f"{day} {_span(w.start, w.end, spot, True)} · score {w.peak} · {w.summary}"
    return title, message


def build_day_plan(trip: Trip, day: date, windows: list[Window],
                   spots: dict[str, Spot]) -> tuple[str, str]:
    """Best window per trip activity on `day` (in each spot's local time)."""
    title = f"{trip_label(trip)} plan · {DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}"
    lines = []
    for key, act in ACTIVITIES.items():
        if key not in trip.activities:
            continue
        todays = [w for w in windows if w.activity == key and w.spot_id in spots
                  and spots[w.spot_id].trip_id in (None, trip.id)
                  and _local(w.start, spots[w.spot_id]).date() == day]
        if not todays:
            lines.append(f"{act.emoji} {act.label}: nothing good")
            continue
        best = max(todays, key=lambda w: w.peak)
        spot = spots[best.spot_id]
        where = "" if key in ("mtb", "ski") else f" at {spot.name}"
        lines.append(f"{act.emoji} {act.label} {_span(best.start, best.end, spot)}{where} ({best.summary})")
    return title, "\n".join(lines)
