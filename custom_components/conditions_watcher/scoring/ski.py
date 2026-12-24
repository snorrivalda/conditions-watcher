"""Resort skiing: lifts running (wind), good light, snow on the ground, powder bonus."""
from __future__ import annotations

from ..models import HourInputs, HourScore, Spot
from ..settings import Settings, SkiSettings
from .base import lerp

RAINING_MM = 0.2
SNOWING_CM = 1.0
FRESH_WINDOW_H = 48
NO_POWDER = 0.85
CHECK = "check the resort is open"


def fresh_snow(hours: list[HourInputs], index: int, window_h: int = FRESH_WINDOW_H) -> float | None:
    """Snowfall (cm) over the window before index; None if history is missing."""
    if index - window_h < 0:
        return None
    vals = [h.snowfall_cm for h in hours[index - window_h:index]]
    return None if any(v is None for v in vals) else sum(vals)


class SkiActivity:
    key = "ski"
    emoji = "⛷️"
    label = "ski"

    def score_hours(self, hours: list[HourInputs], spot: Spot,
                    settings: Settings) -> list[HourScore]:
        return [self._score(hours, i, settings.ski) for i in range(len(hours))]

    def _score(self, hours: list[HourInputs], i: int, cfg: SkiSettings) -> HourScore:
        h = hours[i]

        def zero(reason: str) -> HourScore:
            return HourScore(h.time, 0, (reason,))

        if not h.is_daylight:
            return zero("dark")
        if None in (h.wind_kmh, h.gust_kmh, h.temp_c, h.cloud_low_pct, h.snow_depth_m,
                    h.rain_mm, h.snowfall_cm):
            return zero("no data")
        if h.rain_mm > RAINING_MM:
            return zero("raining")
        if h.snow_depth_m * 100 < cfg.min_snow_depth_cm:
            return zero("not enough snow")
        if h.wind_kmh > cfg.wind_cutoff_kmh:
            return zero(f"lifts likely closed: wind {round(h.wind_kmh)} km/h")
        if h.temp_c > cfg.temp_max_c:
            return zero("slushy")

        reasons: list[str] = []
        wind = 1.0
        if h.wind_kmh > cfg.wind_max_kmh:
            wind = lerp(h.wind_kmh, cfg.wind_max_kmh, cfg.wind_cutoff_kmh, 1.0, 0.5)
            reasons.append(f"windy {round(h.wind_kmh)} km/h")
        if h.gust_kmh > cfg.gust_max_kmh:
            wind *= 0.7
            reasons.append(f"gusts {round(h.gust_kmh)} km/h")

        flat = cfg.flat_light_low_cloud_pct
        if h.cloud_low_pct <= 40:
            light = 1.0
        elif h.cloud_low_pct <= flat:
            light = lerp(h.cloud_low_pct, 40, flat, 1.0, 0.8)
            reasons.append("some low cloud")
        else:
            light = 0.6
            reasons.append("flat light")

        cold = 1.0
        if h.temp_c < cfg.temp_min_c:
            cold = 0.7
            reasons.append("very cold")

        snowing = 1.0
        if h.snowfall_cm >= SNOWING_CM:
            snowing = 0.8
            reasons.append("snowing")

        fresh = fresh_snow(hours, i)
        if fresh is not None and fresh >= cfg.fresh_snow_cm:
            powder = 1.0
            reasons.insert(0, f"powder: {fresh:.0f} cm fresh")
        else:
            powder = NO_POWDER
            reasons.append("no fresh snow")

        return HourScore(h.time, round(100 * wind * light * cold * snowing * powder),
                         tuple(reasons))

    def describe(self, hour: HourInputs, spot: Spot, hours: list[HourInputs]) -> str:
        idx = next((i for i, h in enumerate(hours) if h.time == hour.time), None)
        fresh = fresh_snow(hours, idx) if idx is not None else None
        parts = []
        if fresh:
            parts.append(f"{fresh:.0f} cm fresh")
        if hour.wind_kmh is not None:
            parts.append(f"wind {round(hour.wind_kmh)} km/h")
        if hour.cloud_low_pct is not None:
            parts.append("clear" if hour.cloud_low_pct <= 40 else
                         "some low cloud" if hour.cloud_low_pct <= 70 else "flat light")
        if hour.temp_c is not None:
            parts.append(f"{round(hour.temp_c)} °C")
        return ", ".join(parts) + f" · {CHECK}"
