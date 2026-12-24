"""Snorkelling and free diving: calm, clear, sunny water.

Warm-water spots (trips) want warm air and little wind or waves, ideally sun.
Cold-water spots (Iceland, drysuit) only score well on perfect days: flat,
still, sunny and no recent rain to cloud the water.
"""
from __future__ import annotations

from ..models import HourInputs, HourScore, Spot
from ..settings import Settings, SnorkelSettings
from .base import lerp
from .mtb import rain_lookback

RAINING_MM = 0.2
RUNOFF_WINDOW_H = 48


def _m(x: float) -> str:
    return f"{round(x, 2):g}"


class SnorkelActivity:
    key = "snorkel"
    emoji = "🤿"
    label = "snorkel"

    def score_hours(self, hours: list[HourInputs], spot: Spot,
                    settings: Settings) -> list[HourScore]:
        cfg = settings.snorkel
        rule = self._cold if spot.water == "cold" else self._warm
        return [self._common(hours, i, spot, cfg, rule) for i in range(len(hours))]

    def _common(self, hours, i, spot, cfg, rule) -> HourScore:
        h = hours[i]
        if not h.is_daylight:
            return HourScore(h.time, 0, ("dark",))
        needed = [h.precip_mm, h.wind_kmh, h.gust_kmh, h.temp_c, h.cloud_pct]
        if not spot.sheltered:
            needed.append(h.wave_height_m)
        if any(v is None for v in needed):
            return HourScore(h.time, 0, ("no data",))
        if h.precip_mm > RAINING_MM:
            return HourScore(h.time, 0, ("raining",))
        score, reasons = rule(hours, i, spot, cfg)
        return HourScore(h.time, round(100 * score), tuple(reasons))

    @staticmethod
    def _warm(hours, i, spot: Spot, cfg: SnorkelSettings) -> tuple[float, list[str]]:
        h = hours[i]
        if not spot.sheltered and h.wave_height_m > cfg.warm_wave_max_m:
            return 0, [f"waves {_m(h.wave_height_m)} m"]
        if h.wind_kmh > cfg.warm_wind_max_kmh:
            return 0, [f"windy {round(h.wind_kmh)} km/h"]
        if h.gust_kmh > cfg.warm_gust_max_kmh:
            return 0, [f"gusts {round(h.gust_kmh)} km/h"]
        if h.temp_c < cfg.warm_temp_min_c:
            return 0, ["too cold"]
        reasons: list[str] = []
        wave = 1.0
        if not spot.sheltered and h.wave_height_m > 0.5 * cfg.warm_wave_max_m:
            wave = lerp(h.wave_height_m, 0.5 * cfg.warm_wave_max_m, cfg.warm_wave_max_m, 1.0, 0.8)
            reasons.append("a bit choppy")
        if h.cloud_pct <= 30:
            sun = 1.0
            reasons.append("sunny")
        elif h.cloud_pct <= 70:
            sun = lerp(h.cloud_pct, 30, 70, 1.0, 0.8)
            reasons.append("some cloud")
        else:
            sun = 0.7
            reasons.append("overcast")
        return wave * sun, reasons

    @staticmethod
    def _cold(hours, i, spot: Spot, cfg: SnorkelSettings) -> tuple[float, list[str]]:
        h = hours[i]
        if not spot.sheltered and h.wave_height_m > cfg.cold_wave_max_m:
            return 0, [f"waves {_m(h.wave_height_m)} m"]
        if h.wind_kmh > cfg.cold_wind_cutoff_kmh:
            return 0, [f"windy {round(h.wind_kmh)} km/h"]
        if h.cloud_pct > cfg.cold_cloud_cutoff_pct:
            return 0, ["overcast"]
        if h.temp_c < cfg.cold_temp_min_c:
            return 0, ["too cold"]
        rain = rain_lookback(hours, i, RUNOFF_WINDOW_H)
        if rain is None:
            return 0, ["no data"]
        if rain >= cfg.cold_rain_48h_max_mm:
            return 0, [f"murky: {rain:.0f} mm rain in {RUNOFF_WINDOW_H}h"]
        reasons: list[str] = []
        wind = 1.0
        if h.wind_kmh > cfg.cold_wind_full_kmh:
            wind = lerp(h.wind_kmh, cfg.cold_wind_full_kmh, cfg.cold_wind_cutoff_kmh, 1.0, 0.4)
            reasons.append(f"breezy {round(h.wind_kmh)} km/h")
        sun = 1.0
        if h.cloud_pct > cfg.cold_cloud_full_pct:
            sun = lerp(h.cloud_pct, cfg.cold_cloud_full_pct, cfg.cold_cloud_cutoff_pct, 1.0, 0.4)
            reasons.append(f"{round(h.cloud_pct)}% cloud")
        if not reasons:
            reasons.append("perfect")
        return wind * sun, reasons

    def describe(self, hour: HourInputs, spot: Spot, hours: list[HourInputs]) -> str:
        parts = []
        if not spot.sheltered and hour.wave_height_m is not None:
            w = hour.wave_height_m
            parts.append(f"flat {_m(w)} m" if w <= 0.3 else f"waves {_m(w)} m")
        if hour.wind_kmh is not None:
            parts.append(f"wind {round(hour.wind_kmh)} km/h")
        if hour.cloud_pct is not None:
            parts.append(f"{round(hour.cloud_pct)}% cloud")
        if hour.sea_temp_c is not None:
            parts.append(f"sea {round(hour.sea_temp_c)} °C")
        return ", ".join(parts)
