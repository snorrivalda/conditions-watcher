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
    water: Literal["cold", "warm"] = "warm"
    sheltered: bool = False  # fjord etc.: ignore the open-sea wave forecast

    @classmethod
    def from_dict(cls, d: dict) -> Spot:
        return cls(
            id=d["id"], name=d["name"], lat=float(d["lat"]), lon=float(d["lon"]),
            activities=tuple(d.get("activities", ())),
            offshore_from_deg=d.get("offshore_from_deg"),
            offshore_halfwidth_deg=d.get("offshore_halfwidth_deg", 45),
            drying=d.get("drying", "normal"),
            source=d.get("source", "home"),
            trip_id=d.get("trip_id"),
            water=d.get("water", "warm"),
            sheltered=bool(d.get("sheltered", False)),
        )

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "lat": self.lat, "lon": self.lon,
                "activities": list(self.activities),
                "offshore_from_deg": self.offshore_from_deg,
                "offshore_halfwidth_deg": self.offshore_halfwidth_deg,
                "drying": self.drying, "source": self.source, "trip_id": self.trip_id,
                "water": self.water, "sheltered": self.sheltered}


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
    wave_height_m: float | None = None  # total: swell + wind waves
    cloud_pct: float | None = None
    sea_temp_c: float | None = None
    rain_mm: float | None = None        # liquid only (precip_mm includes snow)
    snowfall_cm: float | None = None
    snow_depth_m: float | None = None
    cloud_low_pct: float | None = None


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


@dataclass(frozen=True)
class ActivityResult:
    scores: list[HourScore]
    windows: list[Window]


@dataclass(frozen=True)
class SpotResult:
    spot: Spot
    inputs: list[HourInputs]
    activities: dict[str, ActivityResult]
    error: str | None = None


@dataclass(frozen=True)
class ConditionsData:
    spots: dict[str, SpotResult]
    active_trips: list[Trip]
    best: Window | None
    complete: bool = True  # False when the trip list or a trip lookup is from a failed read
