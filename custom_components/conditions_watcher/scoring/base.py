"""The interface every activity implements."""
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from ..models import HourInputs, HourScore, Spot
    from ..settings import Settings


def angle_diff(a: float, b: float) -> float:
    """Smallest difference between two compass bearings, 0–180."""
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def lerp(x: float, x0: float, x1: float, y0: float, y1: float) -> float:
    """Linear map of x from [x0, x1] onto [y0, y1]."""
    if x1 == x0:
        return y1
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


class Activity(Protocol):
    key: str
    emoji: str
    label: str

    def score_hours(self, hours: list[HourInputs], spot: Spot,
                    settings: Settings) -> list[HourScore]: ...

    def describe(self, hour: HourInputs, spot: Spot,
                 hours: list[HourInputs]) -> str: ...
