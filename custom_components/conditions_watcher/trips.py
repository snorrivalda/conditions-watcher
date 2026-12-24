"""Recognise trips in calendar event titles like "Surf + bike – Fuerteventura"."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .const import TRIP_WATCH_DAYS_BEFORE
from .models import Trip

_SEPARATOR = re.compile(r"\s+[–—-]\s+|\s*:\s*")
_KEYWORDS = {
    "surf": re.compile(r"\bsurf", re.IGNORECASE),
    "mtb": re.compile(r"\b(bike|biking|mtb|ride|riding)\b", re.IGNORECASE),
    "ski": re.compile(r"\b(ski|skiing|snowboard\w*)\b", re.IGNORECASE),
    "snorkel": re.compile(r"\b(snorkel\w*|dive|diving|free\s?div\w*)\b", re.IGNORECASE),
}


def parse_trip_title(title: str) -> tuple[frozenset[str], str] | None:
    """(activities, place) for titles shaped "<activity words> – <place>"; else None."""
    parts = _SEPARATOR.split(title or "", maxsplit=1)
    if len(parts) != 2 or not parts[1].strip():
        return None
    acts = frozenset(k for k, rx in _KEYWORDS.items() if rx.search(parts[0]))
    if not acts:
        return None
    return acts, parts[1].strip()


def trip_from_event(uid: str, summary: str, location: str | None, start: date,
                    end_exclusive: date) -> Trip | None:
    parsed = parse_trip_title(summary)
    if parsed is None:
        return None
    acts, title_place = parsed
    place = location.strip() if location and location.strip() else title_place
    end = max(start, end_exclusive - timedelta(days=1))
    return Trip(id=uid, title=summary, place=place, activities=acts,
                start=start, end=end, source="calendar")


def trip_label(trip: Trip) -> str:
    """Short name for the trip: the place from its title, else its place."""
    parsed = parse_trip_title(trip.title)
    return parsed[1] if parsed else trip.place


def trip_is_watched(trip: Trip, today: date) -> bool:
    return trip.start - timedelta(days=TRIP_WATCH_DAYS_BEFORE) <= today <= trip.end


def trip_is_on(trip: Trip, day: date) -> bool:
    return trip.start <= day <= trip.end
