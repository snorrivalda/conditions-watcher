from datetime import date, datetime, timedelta, timezone

from custom_components.conditions_watcher.alerts import (
    AlertTracker, SentAlert, build_day_plan, format_window_alert)
from custom_components.conditions_watcher.models import Spot, Trip, Window

NOW = datetime(2026, 12, 18, 9, tzinfo=timezone.utc)  # Friday
SPOT = Spot(id="grindavik", name="Grindavík", lat=63.84, lon=-22.43, activities=("surf",))


def win(start_h, end_h, peak=82, spot="grindavik", activity="surf", summary="1.4 m @ 11 s, light offshore 12 km/h"):
    return Window(spot, activity, NOW + timedelta(hours=start_h), NOW + timedelta(hours=end_h), peak, summary)


def kinds(events):
    return [e.kind for e in events]


def test_new_window_fires_once():
    t = AlertTracker([])
    assert kinds(t.update([win(26, 29)], NOW)) == ["new"]
    assert t.update([win(26, 29)], NOW) == []


def test_shifted_window_is_same_alert():
    t = AlertTracker([])
    t.update([win(26, 29)], NOW)
    assert t.update([win(27, 30)], NOW) == []
    assert t.sent[0].start == NOW + timedelta(hours=27)


def test_beyond_lookahead_waits():
    t = AlertTracker([])
    assert t.update([win(80, 83)], NOW) == []
    assert kinds(t.update([win(80, 83)], NOW + timedelta(hours=10))) == ["new"]


def test_improved_by_ten():
    t = AlertTracker([])
    t.update([win(26, 29, peak=75)], NOW)
    assert t.update([win(26, 29, peak=84)], NOW) == []
    events = t.update([win(26, 29, peak=85)], NOW)
    assert kinds(events) == ["improved"]
    assert t.sent[0].peak == 85


def test_cancelled_when_gone():
    t = AlertTracker([])
    t.update([win(26, 29)], NOW)
    t.update([], NOW)
    events = t.update([], NOW)
    assert kinds(events) == ["cancelled"]
    assert events[0].window is None
    assert t.sent == []


def test_ongoing_window_vanishing_is_not_cancelled():
    t = AlertTracker([])
    t.update([win(1, 4)], NOW)
    assert t.update([], NOW + timedelta(hours=2)) == []


def test_past_alert_dropped_silently():
    t = AlertTracker([])
    t.update([win(1, 3)], NOW)
    assert t.update([], NOW + timedelta(hours=5)) == []
    assert t.sent == []


def test_different_activity_is_separate():
    t = AlertTracker([])
    t.update([win(26, 29)], NOW)
    assert kinds(t.update([win(26, 29), win(26, 29, activity="mtb")], NOW)) == ["new"]


def test_roundtrip_storage():
    t = AlertTracker([])
    t.update([win(26, 29)], NOW)
    restored = AlertTracker([SentAlert.from_dict(s.to_dict()) for s in t.sent])
    assert restored.update([win(26, 29)], NOW) == []


def test_alert_text_new():
    events = AlertTracker([]).update([win(26, 29)], NOW)  # Sat 11:00–14:00 UTC
    title, message = format_window_alert(events[0], SPOT)
    assert title == "🏄 Grindavík: Sat 11–14"
    assert message == "Sat 11:00–14:00 · score 82 · 1.4 m @ 11 s, light offshore 12 km/h"


def test_alert_text_improved_and_cancelled():
    t = AlertTracker([])
    t.update([win(26, 29, peak=70)], NOW)
    title, _ = format_window_alert(t.update([win(26, 29, peak=90)], NOW)[0], SPOT)
    assert title == "⬆️ 🏄 Grindavík: Sat 11–14"
    t.update([], NOW)
    title, message = format_window_alert(t.update([], NOW)[0], SPOT)
    assert title == "❌ Grindavík: Sat 11–14 is off"


def test_alert_text_uses_spot_local_time():
    bali = Spot(id="b", name="Canggu", lat=-8.6, lon=115.1, activities=("surf",), utc_offset_s=8 * 3600)
    w = Window("b", "surf", datetime(2026, 12, 19, 3, tzinfo=timezone.utc),
               datetime(2026, 12, 19, 6, tzinfo=timezone.utc), 80, "x")
    events = AlertTracker([]).update([w], NOW)
    title, _ = format_window_alert(events[0], bali)
    assert title == "🏄 Canggu: Sat 11–14"


TRIP = Trip("u", "Surf + bike – Ericeira", "Ericeira", frozenset({"surf", "mtb"}),
            date(2027, 2, 3), date(2027, 2, 10))
WED = date(2027, 2, 3)
SPOTS = {
    "trip_ericeira_1": Spot("trip_ericeira_1", "Praia do Norte", 38.97, -9.42, ("surf",), source="trip"),
    "trip_ericeira_2": Spot("trip_ericeira_2", "Foz do Lizandro", 38.94, -9.42, ("surf",), source="trip"),
    "trip_ericeira_ride": Spot("trip_ericeira_ride", "Ericeira", 38.96, -9.41, ("mtb",), source="trip"),
}


def at(h):
    return datetime(2027, 2, 3, h, tzinfo=timezone.utc)


def test_day_plan_mixed_trip():
    windows = [
        Window("trip_ericeira_1", "surf", at(8), at(11), 88, "1.3 m @ 12 s, calm"),
        Window("trip_ericeira_2", "surf", at(9), at(12), 74, "1.1 m @ 9 s, calm"),
        Window("trip_ericeira_ride", "mtb", at(13), at(16), 90, "trails dry (1 mm/48h), wind 12 km/h"),
        Window("trip_ericeira_1", "surf", at(8) + timedelta(days=1), at(11) + timedelta(days=1), 99, "other day"),
    ]
    title, message = build_day_plan(TRIP, WED, windows, SPOTS)
    assert title == "Ericeira plan · Wed 3 Feb"
    assert message.splitlines() == [
        "🏄 surf 08–11 at Praia do Norte (1.3 m @ 12 s, calm)",
        "🚵 bike 13–16 (trails dry (1 mm/48h), wind 12 km/h)",
    ]


def test_day_plan_nothing_good():
    title, message = build_day_plan(TRIP, WED, [], SPOTS)
    assert message.splitlines() == ["🏄 surf: nothing good", "🚵 bike: nothing good"]


# --- review fixes: hysteresis (I1) ---

def test_one_missed_refresh_does_not_cancel():
    t = AlertTracker([])
    t.update([win(26, 29)], NOW)
    assert t.update([], NOW) == []                 # dipped below threshold once
    assert t.update([win(26, 29)], NOW) == []      # back: no second "new"


def test_two_missed_refreshes_cancel():
    t = AlertTracker([])
    t.update([win(26, 29)], NOW)
    t.update([], NOW)
    assert kinds(t.update([], NOW)) == ["cancelled"]


def test_split_window_does_not_ping_again():
    t = AlertTracker([])
    t.update([win(26, 32)], NOW)
    assert t.update([win(26, 28), win(29, 32)], NOW) == []


def test_miss_count_survives_storage():
    t = AlertTracker([])
    t.update([win(26, 29)], NOW)
    t.update([], NOW)
    restored = AlertTracker([SentAlert.from_dict(s.to_dict()) for s in t.sent])
    assert kinds(restored.update([], NOW)) == ["cancelled"]


def test_day_plan_snorkel_line_names_the_spot():
    trip = Trip("u", "Snorkel trip – Ericeira", "Ericeira", frozenset({"snorkel"}),
                date(2027, 2, 3), date(2027, 2, 10))
    spots = {"trip_ericeira_snorkel_1": Spot("trip_ericeira_snorkel_1", "Praia dos Pescadores",
                                             38.96, -9.42, ("snorkel",), source="trip")}
    w = Window("trip_ericeira_snorkel_1", "snorkel", at(10), at(14), 90, "flat 0.2 m, wind 5 km/h")
    _, message = build_day_plan(trip, WED, [w], spots)
    assert message == "🤿 snorkel 10–14 at Praia dos Pescadores (flat 0.2 m, wind 5 km/h)"
