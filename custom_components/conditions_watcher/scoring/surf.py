"""Surf scoring: mellow 1–2 m swell, calm or light offshore wind."""
from __future__ import annotations

from ..models import HourInputs, HourScore, Spot
from ..settings import Settings, SurfSettings
from .base import angle_diff, lerp


class SurfActivity:
    key = "surf"
    emoji = "🏄"
    label = "surf"

    def score_hours(self, hours: list[HourInputs], spot: Spot,
                    settings: Settings) -> list[HourScore]:
        return [self._score(h, spot, settings.surf) for h in hours]

    def _score(self, h: HourInputs, spot: Spot, cfg: SurfSettings) -> HourScore:
        def zero(reason: str) -> HourScore:
            return HourScore(h.time, 0, (reason,))

        if not h.is_daylight:
            return zero("dark")
        if None in (h.swell_height_m, h.swell_period_s, h.wind_kmh, h.wind_from_deg):
            return zero("no data")

        height = h.swell_height_m
        if height < cfg.swell_min_m:
            return zero("too small")
        if height > cfg.swell_max_m:
            return zero("too big")
        span = cfg.swell_max_m - cfg.swell_min_m
        band_lo = cfg.swell_min_m + 0.2 * span
        band_hi = cfg.swell_max_m - 0.2 * span
        if height < band_lo:
            h_f = lerp(height, cfg.swell_min_m, band_lo, 0.6, 1.0)
        elif height > band_hi:
            h_f = lerp(height, band_hi, cfg.swell_max_m, 1.0, 0.6)
        else:
            h_f = 1.0

        if h.swell_period_s < cfg.min_period_s:
            return zero("short-period wind swell")
        p_f = 0.8 if h.swell_period_s < cfg.min_period_s + 2 else 1.0

        wind, reason = self._wind(h, spot, cfg)
        if wind == 0:
            return zero(reason)

        reasons = [reason]
        if h_f < 1:
            reasons.append("on the small side" if height < band_lo else "on the big side")
        if p_f < 1:
            reasons.append("short period")
        return HourScore(h.time, round(100 * h_f * p_f * wind), tuple(reasons))

    @staticmethod
    def _wind(h: HourInputs, spot: Spot, cfg: SurfSettings) -> tuple[float, str]:
        speed = h.wind_kmh
        n = round(speed)
        if speed < cfg.calm_kmh:
            return 1.0, "calm"
        if spot.offshore_from_deg is None:
            return 0.0, f"windy {n} km/h"
        diff = angle_diff(h.wind_from_deg, spot.offshore_from_deg)
        if diff <= spot.offshore_halfwidth_deg:
            if speed <= cfg.offshore_max_kmh:
                factor = 1.0 if speed <= 0.75 * cfg.offshore_max_kmh else 0.85
                return factor, "light offshore"
            return 0.0, f"strong offshore {n} km/h"
        if diff >= 135:
            return 0.0, f"onshore {n} km/h"
        return 0.0, f"cross-shore {n} km/h"

    def describe(self, hour: HourInputs, spot: Spot, hours: list[HourInputs]) -> str:
        if hour.swell_height_m is None or hour.swell_period_s is None:
            return "no swell data"
        swell = f"{hour.swell_height_m:.1f} m @ {hour.swell_period_s:.0f} s"
        if hour.wind_kmh is None:
            return swell
        _, reason = self._wind(hour, spot, SurfSettings())
        if reason == "light offshore":
            return f"{swell}, light offshore {round(hour.wind_kmh)} km/h"
        if reason == "calm":
            return f"{swell}, calm"
        return f"{swell}, {reason}"
