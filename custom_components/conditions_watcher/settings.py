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
class SnorkelSettings:
    warm_wave_max_m: float = 0.5
    warm_wind_max_kmh: float = 15
    warm_gust_max_kmh: float = 25
    warm_temp_min_c: float = 22
    cold_wave_max_m: float = 0.3
    cold_wind_full_kmh: float = 8
    cold_wind_cutoff_kmh: float = 12
    cold_cloud_full_pct: float = 30
    cold_cloud_cutoff_pct: float = 60
    cold_rain_48h_max_mm: float = 5
    cold_temp_min_c: float = 5


@dataclass(frozen=True)
class SkiSettings:
    wind_max_kmh: float = 25
    gust_max_kmh: float = 40
    wind_cutoff_kmh: float = 40
    temp_min_c: float = -15
    temp_max_c: float = 3
    min_snow_depth_cm: float = 20
    fresh_snow_cm: float = 5
    flat_light_low_cloud_pct: float = 70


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
    snorkel: SnorkelSettings = field(default_factory=SnorkelSettings)
    ski: SkiSettings = field(default_factory=SkiSettings)
    window: WindowSettings = field(default_factory=WindowSettings)

    @classmethod
    def from_options(cls, options: dict) -> Settings:
        return cls(
            surf=_build(SurfSettings, options.get("surf")),
            mtb=_build(MtbSettings, options.get("mtb")),
            snorkel=_build(SnorkelSettings, options.get("snorkel")),
            ski=_build(SkiSettings, options.get("ski")),
            window=_build(WindowSettings, options.get("window")),
        )
