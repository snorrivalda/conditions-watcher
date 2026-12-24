from datetime import date

from custom_components.conditions_watcher.trips import (
    parse_trip_title, trip_from_event, trip_is_on, trip_is_watched, trip_label)


def test_parse_surf_trip():
    assert parse_trip_title("Surf trip – Ericeira") == (frozenset({"surf"}), "Ericeira")


def test_parse_mixed():
    assert parse_trip_title("Surf + bike – Fuerteventura") == \
        (frozenset({"surf", "mtb"}), "Fuerteventura")


def test_parse_bike_hyphen():
    assert parse_trip_title("MTB trip - Finale Ligure") == (frozenset({"mtb"}), "Finale Ligure")


def test_parse_colon_and_case():
    assert parse_trip_title("SURFING: Taghazout") == (frozenset({"surf"}), "Taghazout")


def test_ignores_non_trips():
    assert parse_trip_title("Ride to airport") is None
    assert parse_trip_title("Dentist – town") is None
    assert parse_trip_title("") is None


def test_location_field_wins():
    t = trip_from_event("uid1", "Surf trip – Ericeira", "Rua X, Ericeira, Portugal",
                        date(2027, 2, 3), date(2027, 2, 11))
    assert t.place == "Rua X, Ericeira, Portugal"
    assert trip_label(t) == "Ericeira"
    assert t.source == "calendar"


def test_empty_location_uses_title():
    t = trip_from_event("uid1", "Surf trip – Ericeira", "  ", date(2027, 2, 3), date(2027, 2, 11))
    assert t.place == "Ericeira"


def test_all_day_end_is_exclusive():
    t = trip_from_event("uid1", "Surf trip – Ericeira", None, date(2027, 2, 3), date(2027, 2, 11))
    assert (t.start, t.end) == (date(2027, 2, 3), date(2027, 2, 10))


def test_single_day_event():
    t = trip_from_event("uid1", "Bike – Hengill", None, date(2027, 2, 3), date(2027, 2, 3))
    assert t.end == date(2027, 2, 3)


def test_non_trip_event_returns_none():
    assert trip_from_event("u", "Dentist", None, date(2027, 2, 3), date(2027, 2, 4)) is None


def test_watched_from_week_before():
    t = trip_from_event("uid1", "Surf trip – Ericeira", None, date(2027, 2, 3), date(2027, 2, 11))
    assert trip_is_watched(t, date(2027, 1, 27))
    assert not trip_is_watched(t, date(2027, 1, 26))
    assert trip_is_watched(t, date(2027, 2, 10))
    assert not trip_is_watched(t, date(2027, 2, 11))
    assert trip_is_on(t, date(2027, 2, 3)) and not trip_is_on(t, date(2027, 2, 2))


def test_parse_snorkel_and_dive_keywords():
    assert parse_trip_title("Snorkel trip – Tenerife") == (frozenset({"snorkel"}), "Tenerife")
    assert parse_trip_title("Surf + dive – Bali") == (frozenset({"surf", "snorkel"}), "Bali")
    assert parse_trip_title("Freediving: Dahab")[0] == frozenset({"snorkel"})


def test_parse_ski_keywords():
    assert parse_trip_title("Ski trip – Chamonix") == (frozenset({"ski"}), "Chamonix")
    assert parse_trip_title("Snowboard: Niseko")[0] == frozenset({"ski"})
    assert parse_trip_title("Skiing + bike – Åre")[0] == frozenset({"ski", "mtb"})
