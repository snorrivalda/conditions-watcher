from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.conditions_watcher.const import DOMAIN
from custom_components.conditions_watcher.settings import Settings

from .helpers import MOD, FakeFetch

pytestmark = pytest.mark.usefixtures("auto_enable_custom_integrations")


@pytest.fixture(autouse=True)
def no_network():
    with patch(f"{MOD}.fetch_hours", FakeFetch()):
        yield


async def start(hass, seed=True):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"add_iceland_spots": seed})
    await hass.async_block_till_done()
    return result


async def options_step(hass, entry, step, user_input=None, *more):
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["type"] is FlowResultType.MENU
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": step})
    for inp in ([user_input] if user_input is not None else []) + list(more):
        r = await hass.config_entries.options.async_configure(r["flow_id"], inp)
    await hass.async_block_till_done()
    return r


async def test_user_step_seeds_iceland_spots(hass):
    result = await start(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Conditions Watcher"
    spots = result["options"]["spots"]
    assert [s["name"] for s in spots] == ["Þorlákshöfn", "Grindavík", "Sandvík",
                                         "Straumsvík", "Hvalfjörður", "Bláfjöll", "Skálafell",
                                         "Heiðmörk", "Esja", "Úlfarsfell", "Hengill"]
    assert [s["id"] for s in spots] == ["thorlakshofn", "grindavik", "sandvik",
                                       "straumsvik", "hvalfjordur", "blafjoll", "skalafell",
                                       "heidmork", "esja", "ulfarsfell", "hengill"]
    trails = {s["id"]: s for s in spots}
    assert all(trails[t]["activities"] == ["mtb"] for t in ("heidmork", "esja", "ulfarsfell", "hengill"))
    assert (trails["heidmork"]["drying"], trails["hengill"]["drying"]) == ("fast", "fast")
    assert (trails["esja"]["drying"], trails["ulfarsfell"]["drying"]) == ("normal", "normal")
    assert {s["id"]: s for s in spots}["blafjoll"]["activities"] == ["ski"]
    by_id = {s["id"]: s for s in spots}
    assert by_id["grindavik"]["activities"] == ["surf", "snorkel"]
    assert by_id["grindavik"]["water"] == "cold"
    assert by_id["straumsvik"]["activities"] == ["snorkel"]
    assert by_id["hvalfjordur"]["sheltered"] is True
    assert by_id["straumsvik"]["sheltered"] is True


async def test_user_step_without_seed(hass):
    result = await start(hass, seed=False)
    assert result["options"]["spots"] == []


async def test_single_instance(hass):
    await start(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_add_edit_and_remove_spot(hass):
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await options_step(hass, entry, "add_spot", {
        "name": "Grindavík", "location": {"latitude": 63.83, "longitude": -22.40},
        "activities": ["surf", "mtb"], "offshore": "NE", "drying": "fast",
        "water": "cold", "sheltered": True})
    spots = entry.options["spots"]
    assert spots[-1]["id"] == "grindavik_2"
    assert (spots[-1]["water"], spots[-1]["sheltered"]) == ("cold", True)
    assert spots[-1]["offshore_from_deg"] == 45
    assert spots[-1]["activities"] == ["surf", "mtb"]

    await options_step(hass, entry, "edit_spot", {"spot": "grindavik_2"}, {
        "name": "Grindavík east", "location": {"latitude": 63.83, "longitude": -22.40},
        "activities": ["mtb"], "offshore": "none", "drying": "normal",
        "water": "warm", "sheltered": False})
    edited = next(s for s in entry.options["spots"] if s["id"] == "grindavik_2")
    assert (edited["name"], edited["activities"], edited["offshore_from_deg"]) == \
        ("Grindavík east", ["mtb"], None)

    await options_step(hass, entry, "remove_spot", {"spots": ["grindavik_2", "sandvik"]})
    assert [s["id"] for s in entry.options["spots"]] == ["thorlakshofn", "grindavik",
                                                        "straumsvik", "hvalfjordur",
                                                        "blafjoll", "skalafell", "heidmork",
                                                        "esja", "ulfarsfell", "hengill"]


async def test_edit_surf_thresholds(hass):
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await options_step(hass, entry, "surf_settings", {
        "swell_min_m": 1.0, "swell_max_m": 2.5, "min_period_s": 8, "calm_kmh": 10,
        "offshore_max_kmh": 20})
    assert Settings.from_options(entry.options).surf.swell_max_m == 2.5


async def test_notify_choices_only_mobile_app(hass):
    async_mock_service(hass, "notify", "mobile_app_iphone")
    async_mock_service(hass, "notify", "persistent_notification")
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "notifications"})
    schema = r["data_schema"].schema
    key = next(k for k in schema if k == "notify_service")
    options = schema[key].config["options"]
    assert [o["value"] if isinstance(o, dict) else o for o in options] == ["mobile_app_iphone"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"notify_service": "mobile_app_iphone"})
    await hass.async_block_till_done()
    assert entry.options["notify_service"] == "mobile_app_iphone"


async def test_trips_settings(hass):
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await options_step(hass, entry, "trips", {"calendar_entity": "calendar.family", "plan_time": "20:30:00"})
    assert entry.options["calendar_entity"] == "calendar.family"
    assert entry.options["plan_time"] == "20:30:00"


async def test_add_and_remove_manual_trip(hass):
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await options_step(hass, entry, "add_manual_trip", {
        "place": "Biarritz", "activities": ["surf"], "start": "2027-05-12", "end": "2027-05-18"})
    trips = entry.options["manual_trips"]
    assert trips[0]["place"] == "Biarritz" and trips[0]["start"] == "2027-05-12"
    await options_step(hass, entry, "remove_manual_trip", {"trips": [trips[0]["id"]]})
    assert entry.options["manual_trips"] == []


async def test_manual_trip_end_before_start_rejected(hass):
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    r = await options_step(hass, entry, "add_manual_trip", {
        "place": "Biarritz", "activities": ["surf"], "start": "2027-05-18", "end": "2027-05-12"})
    assert r["type"] is FlowResultType.FORM
    assert r["errors"] == {"end": "end_before_start"}


async def test_edit_snorkel_thresholds(hass):
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "snorkel_settings"})
    defaults = {k.schema: k.default() for k in r["data_schema"].schema}
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {**defaults, "warm_temp_min_c": 20})
    await hass.async_block_till_done()
    assert Settings.from_options(entry.options).snorkel.warm_temp_min_c == 20


async def test_edit_ski_thresholds(hass):
    await start(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "ski_settings"})
    defaults = {k.schema: k.default() for k in r["data_schema"].schema}
    await hass.config_entries.options.async_configure(r["flow_id"], {**defaults, "wind_cutoff_kmh": 45})
    await hass.async_block_till_done()
    assert Settings.from_options(entry.options).ski.wind_cutoff_kmh == 45


# ---- built-in spots added in later versions reach existing installs ----

from custom_components.conditions_watcher.const import HOME_SPOTS_ICELAND  # noqa: E402

FIRST_SEED = ["thorlakshofn", "grindavik", "sandvik", "straumsvik", "hvalfjordur"]
ALL_IDS = [s["id"] for s in HOME_SPOTS_ICELAND]


async def _load(hass, options):
    entry = MockConfigEntry(domain=DOMAIN, title="Conditions Watcher", data={}, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _first_seed_spots():
    return [dict(s) for s in HOME_SPOTS_ICELAND if s["id"] in FIRST_SEED]


async def test_install_from_first_seed_gets_ski_and_trail_spots(hass):
    entry = await _load(hass, {"spots": _first_seed_spots(), "manual_trips": []})
    assert [s["id"] for s in entry.options["spots"]] == ALL_IDS
    assert entry.options["seeded_ids"] == ALL_IDS
    assert hass.states.get("sensor.blafjoll_ski_score_now") is not None
    assert hass.states.get("sensor.hengill_mtb_next_good_window") is not None


async def test_old_install_keeps_removed_first_seed_spots_removed(hass):
    spots = [s for s in _first_seed_spots() if s["id"] != "sandvik"]
    entry = await _load(hass, {"spots": spots, "manual_trips": []})
    ids = [s["id"] for s in entry.options["spots"]]
    assert "sandvik" not in ids and "blafjoll" in ids


async def test_spot_removed_after_upgrade_stays_removed(hass):
    spots = [dict(s) for s in HOME_SPOTS_ICELAND if s["id"] != "esja"]
    entry = await _load(hass, {"spots": spots, "manual_trips": [], "seeded_ids": ALL_IDS})
    assert "esja" not in [s["id"] for s in entry.options["spots"]]


async def test_install_that_declined_iceland_spots_gets_none(hass):
    mine = {"id": "home", "name": "Home", "lat": 1.0, "lon": 2.0, "activities": ["surf"],
            "offshore_from_deg": 0}
    entry = await _load(hass, {"spots": [mine], "manual_trips": []})
    assert [s["id"] for s in entry.options["spots"]] == ["home"]


async def test_new_install_records_seeded_ids(hass):
    result = await start(hass)
    assert result["options"]["seeded_ids"] == ALL_IDS


async def test_new_install_without_iceland_spots_stays_empty_after_reload(hass):
    result = await start(hass, seed=False)
    entry = hass.config_entries.async_get_entry(result["result"].entry_id)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.options["spots"] == []
