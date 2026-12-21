"""User-tunable thresholds, with the defaults agreed in the design."""
from __future__ import annotations

from dataclasses import dataclass, field, fields


@dataclass(frozen=True)
class SurfSettings:
    swell_min_m: float = 1.0
    swell_max_m: float = 2.0
    min_period_s: float = 8
    calm_kmh: float = 10
    offshore_max_kmh: float = 20


@dataclass(frozen=True)
class MtbSettings:
    rain_limit_mm: float = 5
    wind_max_kmh: float = 20
    gust_max_kmh: float = 35
    wind_cutoff_kmh: float = 30
    temp_min_c: float = 2
    temp_max_c: float = 32


@dataclass(frozen=True)
class WindowSettings:
    threshold: int = 70
    min_hours: int = 2


def _build(cls, values: dict | None):
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in (values or {}).items() if k in known})


@dataclass(frozen=True)
class Settings:
    surf: SurfSettings = field(default_factory=SurfSettings)
    mtb: MtbSettings = field(default_factory=MtbSettings)
    window: WindowSettings = field(default_factory=WindowSettings)

    @classmethod
    def from_options(cls, options: dict) -> Settings:
        return cls(
            surf=_build(SurfSettings, options.get("surf")),
            mtb=_build(MtbSettings, options.get("mtb")),
            window=_build(WindowSettings, options.get("window")),
        )
