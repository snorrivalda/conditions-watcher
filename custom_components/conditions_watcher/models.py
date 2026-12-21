"""Plain data types shared by the core and the Home Assistant layer."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal


@dataclass(frozen=True)
class Spot:
    id: str
    name: str
    lat: float
    lon: float
    activities: tuple[str, ...]
    offshore_from_deg: float | None = None
    offshore_halfwidth_deg: float = 45
    drying: Literal["fast", "normal", "slow"] = "normal"
    source: Literal["home", "trip"] = "home"
    trip_id: str | None = None
    utc_offset_s: int = 0

    @classmethod
    def from_dict(cls, d: dict) -> Spot:
        return cls(
            id=d["id"], name=d["name"], lat=float(d["lat"]), lon=float(d["lon"]),
            activities=tuple(d.get("activities", ())),
            offshore_from_deg=d.get("offshore_from_deg"),
            offshore_halfwidth_deg=d.get("offshore_halfwidth_deg", 45),
            drying=d.get("drying", "normal"),
        )


@dataclass(frozen=True)
class HourInputs:
    time: datetime
    is_daylight: bool
    swell_height_m: float | None = None
    swell_period_s: float | None = None
    wind_kmh: float | None = None
    gust_kmh: float | None = None
    wind_from_deg: float | None = None
    precip_mm: float | None = None
    temp_c: float | None = None
    soil_moisture: float | None = None


@dataclass(frozen=True)
class HourScore:
    time: datetime
    score: int
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Window:
    """A run of good hours. end is exclusive; times are UTC."""
    spot_id: str
    activity: str
    start: datetime
    end: datetime
    peak: int
    summary: str


@dataclass(frozen=True)
class Trip:
    """A trip; end is inclusive."""
    id: str
    title: str
    place: str
    activities: frozenset[str]
    start: date
    end: date
    source: Literal["calendar", "manual"] = "calendar"
