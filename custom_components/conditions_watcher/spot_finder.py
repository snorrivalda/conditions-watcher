"""Find surf spots near a trip from OpenStreetMap, and guess their offshore wind."""
from __future__ import annotations

import asyncio
import logging
import math
import re
import unicodedata

import aiohttp

from .models import Spot, Trip

_LOGGER = logging.getLogger(__name__)
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
TIMEOUT = aiohttp.ClientTimeout(total=25)
MIN_SPACING_KM = 2.0
_ASCII = str.maketrans({"þ": "th", "Þ": "Th", "ð": "d", "Ð": "D", "æ": "ae", "Æ": "Ae",
                        "ø": "o", "Ø": "O", "ß": "ss"})


class SpotLookupError(Exception):
    """OpenStreetMap couldn't be asked; try again later."""


def slugify(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.translate(_ASCII))
    ascii_text = folded.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_") or "spot"


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def _bearing(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(x, y)) % 360


def _seg_distance(lat, lon, a, b) -> float:
    """Distance from point to segment a-b in a local flat projection (km-ish units)."""
    k = math.cos(math.radians(lat))
    px, py = lon * k, lat
    ax, ay, bx, by = a[1] * k, a[0], b[1] * k, b[0]
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def offshore_from_coastline(lat: float, lon: float,
                            coastline_ways: list[list[tuple[float, float]]]) -> float | None:
    """Direction offshore wind blows from, using the nearest coastline segment.

    OSM coastlines run with land on the left, so land lies at bearing − 90°.
    """
    best = None
    for way in coastline_ways:
        for a, b in zip(way, way[1:]):
            d = _seg_distance(lat, lon, a, b)
            if best is None or d < best[0]:
                best = (d, a, b)
    if best is None:
        return None
    _, a, b = best
    return (_bearing(a[0], a[1], b[0], b[1]) - 90) % 360


async def _overpass(session: aiohttp.ClientSession, query: str) -> list[dict]:
    async with session.post(OVERPASS_URL, data={"data": query}, timeout=TIMEOUT) as resp:
        resp.raise_for_status()
        return (await resp.json(content_type=None)).get("elements", [])


def _points(elements: list[dict]) -> list[tuple[float, float, str | None]]:
    out = []
    for el in elements:
        c = el.get("center") or el
        if "lat" in c and "lon" in c:
            out.append((float(c["lat"]), float(c["lon"]), (el.get("tags") or {}).get("name")))
    return out


async def _offshore_for(session, lat, lon) -> float | None:
    try:
        elements = await _overpass(
            session, f'[out:json][timeout:25];way["natural"="coastline"](around:1000,{lat},{lon});out geom;')
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
        _LOGGER.warning("Coastline lookup failed near %s,%s: %s", lat, lon, err)
        return None
    ways = [[(g["lat"], g["lon"]) for g in el.get("geometry", [])] for el in elements]
    return offshore_from_coastline(lat, lon, [w for w in ways if len(w) >= 2])


_SITE_TAGS = {
    "surf": '["sport"="surfing"]',
    "snorkel": '["sport"~"^(scuba_diving|snorkeling|snorkelling|free_diving)$"]',
}


async def find_trip_surf_spots(session: aiohttp.ClientSession, trip: Trip, lat: float,
                               lon: float, radius_km: float = 30, limit: int = 3,
                               label: str | None = None, activity: str = "surf") -> list[Spot]:
    """Up to `limit` surf breaks or snorkel sites (else beaches) near the stay, nearest first.

    Raises SpotLookupError if OpenStreetMap can't be reached, so callers retry.
    """
    radius_m = int(radius_km * 1000)
    label = label or trip.place
    try:
        found = _points(await _overpass(
            session, f'[out:json][timeout:25];nwr{_SITE_TAGS[activity]}(around:{radius_m},{lat},{lon});out center tags;'))
        if not found:
            found = _points(await _overpass(
                session, f'[out:json][timeout:25];nwr["natural"="beach"](around:{radius_m},{lat},{lon});out center tags;'))
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
        raise SpotLookupError(f"surf spot lookup failed for {trip.title}: {err}") from err

    found.sort(key=lambda p: distance_km(lat, lon, p[0], p[1]))
    chosen: list[tuple[float, float, str | None]] = []
    for p in found:
        if all(distance_km(p[0], p[1], c[0], c[1]) >= MIN_SPACING_KM for c in chosen):
            chosen.append(p)
        if len(chosen) == limit:
            break

    prefix = f"trip_{slugify(label)}" + ("" if activity == "surf" else f"_{activity}")
    spots = []
    for n, (plat, plon, name) in enumerate(chosen, start=1):
        offshore = await _offshore_for(session, plat, plon) if activity == "surf" else None
        spots.append(Spot(
            id=f"{prefix}_{n}", name=name or f"{label} beach {n}", lat=plat, lon=plon,
            activities=(activity,), offshore_from_deg=offshore,
            drying="normal", source="trip", trip_id=trip.id, water="warm"))
    return spots
