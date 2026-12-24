import json
import re
from datetime import date
from pathlib import Path

import aiohttp
from aioresponses import aioresponses

from custom_components.conditions_watcher.models import Trip
from custom_components.conditions_watcher.scoring.base import angle_diff
from custom_components.conditions_watcher.spot_finder import (
    SpotLookupError, find_trip_surf_spots, offshore_from_coastline, slugify)

FIX = Path(__file__).parent / "fixtures"
OVERPASS = re.compile(r"^https://overpass-api\.de/api/interpreter.*")
TRIP = Trip(id="uid1", title="Surf trip – Ericeira", place="Ericeira",
            activities=frozenset({"surf"}), start=date(2027, 2, 3), end=date(2027, 2, 10),
            source="calendar")


def load(name):
    return json.loads((FIX / name).read_text())


def test_slugify_ascii():
    assert slugify("Þorlákshöfn") == "thorlakshofn"
    assert slugify("Ribeira d'Ilhas") == "ribeira_d_ilhas"


def test_offshore_from_east_west_coastline():
    # running west -> east, land on the left (north): offshore wind comes from the north
    way = [(64.0, -22.5), (64.0, -22.4)]
    assert angle_diff(offshore_from_coastline(63.99, -22.45, [way]), 0) < 1


def test_offshore_from_north_south_coastline():
    # running north -> south, land on the left (east), sea to the west
    way = [(39.0, -9.42), (38.9, -9.42)]
    assert round(offshore_from_coastline(38.95, -9.43, [way])) == 90


def test_offshore_picks_nearest_segment():
    near = [(39.0, -9.42), (38.9, -9.42)]
    far = [(40.0, -9.0), (40.0, -8.9)]
    assert round(offshore_from_coastline(38.95, -9.43, [far, near])) == 90


def test_offshore_without_coastline_is_none():
    assert offshore_from_coastline(0, 0, []) is None


async def test_finds_tagged_surf_spots():
    with aioresponses() as m:
        m.post(OVERPASS, payload=load("overpass_surf_ericeira.json"))
        m.post(OVERPASS, payload=load("overpass_coastline.json"), repeat=True)
        async with aiohttp.ClientSession() as s:
            spots = await find_trip_surf_spots(s, TRIP, 38.96, -9.41)
    assert [sp.name for sp in spots] == ["Praia do Norte", "Foz do Lizandro", "Ribeira d'Ilhas"]
    assert [sp.id for sp in spots] == ["trip_ericeira_1", "trip_ericeira_2", "trip_ericeira_3"]
    assert all(angle_diff(sp.offshore_from_deg, 90) < 10 for sp in spots)
    assert all(sp.source == "trip" and sp.trip_id == "uid1" for sp in spots)
    assert all(sp.activities == ("surf",) for sp in spots)


async def test_falls_back_to_beaches():
    with aioresponses() as m:
        m.post(OVERPASS, payload=load("overpass_empty.json"))
        m.post(OVERPASS, payload=load("overpass_beaches.json"))
        m.post(OVERPASS, payload=load("overpass_empty.json"), repeat=True)
        async with aiohttp.ClientSession() as s:
            spots = await find_trip_surf_spots(s, TRIP, 38.96, -9.41)
    assert [sp.name for sp in spots] == ["Praia dos Pescadores", "Ericeira beach 2"]
    assert all(sp.offshore_from_deg is None for sp in spots)


async def test_overpass_failure_raises_so_it_retries():
    import pytest
    with aioresponses() as m:
        m.post(OVERPASS, status=504, repeat=True)
        async with aiohttp.ClientSession() as s:
            with pytest.raises(SpotLookupError):
                await find_trip_surf_spots(s, TRIP, 38.96, -9.41)


async def test_snorkel_spots_use_their_own_ids_and_warm_water():
    trip = Trip(id="uid2", title="Snorkel trip – Ericeira", place="Ericeira",
                activities=frozenset({"snorkel"}), start=date(2027, 2, 3),
                end=date(2027, 2, 10), source="calendar")
    with aioresponses() as m:
        m.post(OVERPASS, payload=load("overpass_empty.json"))      # snorkel/dive sites
        m.post(OVERPASS, payload=load("overpass_beaches.json"))    # beaches
        async with aiohttp.ClientSession() as s:
            spots = await find_trip_surf_spots(s, trip, 38.96, -9.41, activity="snorkel")
        bodies = [str(c.kwargs.get("data")) for calls in m.requests.values() for c in calls]
    assert [sp.id for sp in spots] == ["trip_ericeira_snorkel_1", "trip_ericeira_snorkel_2"]
    assert all(sp.activities == ("snorkel",) and sp.water == "warm" for sp in spots)
    assert any("scuba_diving" in b for b in bodies)
    assert not any("coastline" in b for b in bodies)  # offshore direction isn't needed
