"""Mountain-bike scoring: dry singletrack first, then wind."""
from __future__ import annotations

from ..models import HourInputs, HourScore, Spot
from ..settings import MtbSettings, Settings
from .base import lerp

# (rain-sum window, downpour window) in hours, by how fast the ground drains.
LOOKBACK_H = {"fast": (24, 36), "normal": (48, 72), "slow": (72, 120)}
RAINING_MM = 0.2
DOWNPOUR_MM = 4.0
SATURATED = 0.40


def rain_lookback(hours: list[HourInputs], index: int, window_h: int) -> float | None:
    """Rain over the window_h hours before index; None if any of them is missing."""
    if index - window_h < 0:
        return None
    total = 0.0
    for h in hours[index - window_h:index]:
        if h.precip_mm is None:
            return None
        total += h.precip_mm
    return total


class MtbActivity:
    key = "mtb"
    emoji = "🚵"
    label = "bike"

    def score_hours(self, hours: list[HourInputs], spot: Spot,
                    settings: Settings) -> list[HourScore]:
        return [self._score(hours, i, spot, settings.mtb) for i in range(len(hours))]

    def _score(self, hours: list[HourInputs], i: int, spot: Spot,
               cfg: MtbSettings) -> HourScore:
        h = hours[i]

        def zero(reason: str) -> HourScore:
            return HourScore(h.time, 0, (reason,))

        sum_h, burst_h = LOOKBACK_H.get(spot.drying, LOOKBACK_H["normal"])
        if not h.is_daylight:
            return zero("dark")
        recent = rain_lookback(hours, i, sum_h)
        burst_ok = rain_lookback(hours, i, burst_h) is not None
        if None in (h.precip_mm, h.wind_kmh, h.gust_kmh, h.temp_c, recent) or not burst_ok:
            return zero("no data")
        if h.precip_mm > RAINING_MM:
            return zero("raining")
        if h.temp_c < cfg.temp_min_c:
            return zero("too cold")
        if h.temp_c > cfg.temp_max_c:
            return zero("too hot")
        for k in range(1, burst_h + 1):
            if hours[i - k].precip_mm >= DOWNPOUR_MM:
                return zero(f"downpour {k}h ago")

        reasons: list[str] = []
        full_dry = 0.4 * cfg.rain_limit_mm
        if recent <= full_dry:
            dry = 1.0
            reasons.append("trails dry")
        elif recent <= cfg.rain_limit_mm:
            dry = lerp(recent, full_dry, cfg.rain_limit_mm, 1.0, 0.5)
            reasons.append(f"trails damp: {recent:.0f} mm in {sum_h}h")
        else:
            return zero(f"trails wet: {recent:.0f} mm in {sum_h}h")

        soil = 1.0
        if h.soil_moisture is not None and h.soil_moisture > SATURATED:
            soil = 0.6
            reasons.append("ground saturated")

        if h.wind_kmh > cfg.wind_cutoff_kmh:
            return zero(f"too windy {round(h.wind_kmh)} km/h")
        if h.wind_kmh <= cfg.wind_max_kmh:
            wind = 1.0
        else:
            wind = lerp(h.wind_kmh, cfg.wind_max_kmh, cfg.wind_cutoff_kmh, 1.0, 0.5)
            reasons.append(f"windy {round(h.wind_kmh)} km/h")
        if h.gust_kmh > cfg.gust_max_kmh:
            wind *= 0.7
            reasons.append(f"gusts {round(h.gust_kmh)} km/h")

        return HourScore(h.time, round(100 * dry * soil * wind), tuple(reasons))

    def describe(self, hour: HourInputs, spot: Spot, hours: list[HourInputs]) -> str:
        sum_h = LOOKBACK_H.get(spot.drying, LOOKBACK_H["normal"])[0]
        idx = next((i for i, h in enumerate(hours) if h.time == hour.time), None)
        recent = rain_lookback(hours, idx, sum_h) if idx is not None else None
        rain = f"trails dry ({recent:.0f} mm/{sum_h}h)" if recent is not None else "trails: no data"
        wind = f", wind {round(hour.wind_kmh)} km/h" if hour.wind_kmh is not None else ""
        return rain + wind
