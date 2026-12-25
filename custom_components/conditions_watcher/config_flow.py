"""Setup and options screens: spots, thresholds, trips, notifications. No YAML."""
from __future__ import annotations

import copy
from datetime import date
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

from .const import DEFAULT_PLAN_TIME, DOMAIN, HOME_SPOTS_ICELAND
from .scoring import ACTIVITIES
from .settings import MtbSettings, SkiSettings, SnorkelSettings, SurfSettings, WindowSettings
from .spot_finder import slugify

COMPASS = {"none": None, "N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225,
           "W": 270, "NW": 315}
DRYING = ["fast", "normal", "slow"]
WATER = ["warm", "cold"]


def _unique_id(base: str, taken: set[str]) -> str:
    slug, n = slugify(base), 2
    candidate = slug
    while candidate in taken:
        candidate, n = f"{slug}_{n}", n + 1
    return candidate


def _activities_selector() -> sel.SelectSelector:
    return sel.SelectSelector(sel.SelectSelectorConfig(
        options=list(ACTIVITIES), multiple=True, translation_key="activity"))


def _spot_schema(spot: dict | None = None) -> vol.Schema:
    spot = spot or {}
    offshore = next((k for k, v in COMPASS.items() if v == spot.get("offshore_from_deg")), "none")
    loc = {"latitude": spot["lat"], "longitude": spot["lon"]} if "lat" in spot else None
    return vol.Schema({
        vol.Required("name", default=spot.get("name", "")): str,
        (vol.Required("location", default=loc) if loc else vol.Required("location")):
            sel.LocationSelector(sel.LocationSelectorConfig(radius=False)),
        vol.Required("activities", default=spot.get("activities", ["surf"])): _activities_selector(),
        vol.Required("offshore", default=offshore): sel.SelectSelector(sel.SelectSelectorConfig(
            options=list(COMPASS), translation_key="offshore")),
        vol.Required("drying", default=spot.get("drying", "normal")): sel.SelectSelector(
            sel.SelectSelectorConfig(options=DRYING, translation_key="drying")),
        vol.Required("water", default=spot.get("water", "warm")): sel.SelectSelector(
            sel.SelectSelectorConfig(options=WATER, translation_key="water")),
        vol.Required("sheltered", default=bool(spot.get("sheltered", False))): bool,
    })


def _spot_from_input(spot_id: str, data: dict) -> dict:
    return {"id": spot_id, "name": data["name"].strip(),
            "lat": float(data["location"]["latitude"]), "lon": float(data["location"]["longitude"]),
            "activities": list(data["activities"]), "offshore_from_deg": COMPASS[data["offshore"]],
            "drying": data["drying"], "water": data.get("water", "warm"),
            "sheltered": bool(data.get("sheltered", False))}


def _number(step: float, unit: str | None = None, maximum: float = 200) -> sel.NumberSelector:
    config = {"min": 0, "max": maximum, "step": step, "mode": sel.NumberSelectorMode.BOX}
    if unit:
        config["unit_of_measurement"] = unit
    return sel.NumberSelector(sel.NumberSelectorConfig(**config))


THRESHOLDS = {
    "surf_settings": ("surf", SurfSettings, {
        "swell_min_m": _number(0.1, "m", 10), "swell_max_m": _number(0.1, "m", 10),
        "min_period_s": _number(1, "s", 30), "calm_kmh": _number(1, "km/h"),
        "offshore_max_kmh": _number(1, "km/h")}),
    "mtb_settings": ("mtb", MtbSettings, {
        "rain_limit_mm": _number(0.5, "mm", 100), "wind_max_kmh": _number(1, "km/h"),
        "gust_max_kmh": _number(1, "km/h"), "wind_cutoff_kmh": _number(1, "km/h"),
        "temp_min_c": sel.NumberSelector(sel.NumberSelectorConfig(
            min=-30, max=50, step=1, unit_of_measurement="°C", mode=sel.NumberSelectorMode.BOX)),
        "temp_max_c": sel.NumberSelector(sel.NumberSelectorConfig(
            min=-30, max=50, step=1, unit_of_measurement="°C", mode=sel.NumberSelectorMode.BOX))}),
    "snorkel_settings": ("snorkel", SnorkelSettings, {
        "warm_wave_max_m": _number(0.05, "m", 5), "warm_wind_max_kmh": _number(1, "km/h"),
        "warm_gust_max_kmh": _number(1, "km/h"),
        "warm_temp_min_c": sel.NumberSelector(sel.NumberSelectorConfig(
            min=-30, max=50, step=1, unit_of_measurement="°C", mode=sel.NumberSelectorMode.BOX)),
        "cold_wave_max_m": _number(0.05, "m", 5), "cold_wind_full_kmh": _number(1, "km/h"),
        "cold_wind_cutoff_kmh": _number(1, "km/h"), "cold_cloud_full_pct": _number(5, "%", 100),
        "cold_cloud_cutoff_pct": _number(5, "%", 100), "cold_rain_48h_max_mm": _number(0.5, "mm", 100),
        "cold_temp_min_c": sel.NumberSelector(sel.NumberSelectorConfig(
            min=-30, max=50, step=1, unit_of_measurement="°C", mode=sel.NumberSelectorMode.BOX))}),
    "ski_settings": ("ski", SkiSettings, {
        "wind_max_kmh": _number(1, "km/h"), "gust_max_kmh": _number(1, "km/h"),
        "wind_cutoff_kmh": _number(1, "km/h"),
        "temp_min_c": sel.NumberSelector(sel.NumberSelectorConfig(
            min=-40, max=20, step=1, unit_of_measurement="°C", mode=sel.NumberSelectorMode.BOX)),
        "temp_max_c": sel.NumberSelector(sel.NumberSelectorConfig(
            min=-40, max=20, step=1, unit_of_measurement="°C", mode=sel.NumberSelectorMode.BOX)),
        "min_snow_depth_cm": _number(5, "cm", 500), "fresh_snow_cm": _number(1, "cm", 200),
        "flat_light_low_cloud_pct": _number(5, "%", 100)}),
    "window_settings": ("window", WindowSettings, {
        "threshold": _number(1, None, 100), "min_hours": _number(1, "h", 12)}),
}


class ConditionsWatcherConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=vol.Schema(
                {vol.Required("add_iceland_spots", default=True): bool}))
        spots = copy.deepcopy(HOME_SPOTS_ICELAND) if user_input["add_iceland_spots"] else []
        return self.async_create_entry(title="Conditions Watcher", data={}, options={
            "spots": spots, "manual_trips": [], "surf": {}, "mtb": {}, "window": {},
            "plan_time": DEFAULT_PLAN_TIME,
            "seeded_ids": [s["id"] for s in HOME_SPOTS_ICELAND]})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ConditionsWatcherOptionsFlow()


class ConditionsWatcherOptionsFlow(OptionsFlow):
    def __init__(self) -> None:
        self._editing: str | None = None

    @property
    def _opts(self) -> dict:
        return copy.deepcopy(dict(self.config_entry.options))

    def _save(self, opts: dict) -> ConfigFlowResult:
        return self.async_create_entry(data=opts)

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=[
            "add_spot", "edit_spot", "remove_spot", "surf_settings", "mtb_settings",
            "snorkel_settings", "ski_settings", "window_settings", "trips", "notifications", "add_manual_trip", "remove_manual_trip"])

    def _spot_choices(self) -> list[dict]:
        return [{"value": s["id"], "label": s["name"]} for s in self._opts.get("spots", [])]

    # ---- spots ----
    async def async_step_add_spot(self, user_input=None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="add_spot", data_schema=_spot_schema())
        opts = self._opts
        taken = {s["id"] for s in opts.get("spots", [])}
        opts.setdefault("spots", []).append(
            _spot_from_input(_unique_id(user_input["name"], taken), user_input))
        return self._save(opts)

    async def async_step_edit_spot(self, user_input=None) -> ConfigFlowResult:
        choices = self._spot_choices()
        if not choices:
            return self.async_abort(reason="no_spots")
        if user_input is None:
            return self.async_show_form(step_id="edit_spot", data_schema=vol.Schema({
                vol.Required("spot"): sel.SelectSelector(sel.SelectSelectorConfig(options=choices))}))
        self._editing = user_input["spot"]
        return await self.async_step_edit_spot_details()

    async def async_step_edit_spot_details(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts
        current = next(s for s in opts["spots"] if s["id"] == self._editing)
        if user_input is None:
            return self.async_show_form(step_id="edit_spot_details",
                                        data_schema=_spot_schema(current))
        opts["spots"] = [_spot_from_input(self._editing, user_input) if s["id"] == self._editing
                         else s for s in opts["spots"]]
        return self._save(opts)

    async def async_step_remove_spot(self, user_input=None) -> ConfigFlowResult:
        choices = self._spot_choices()
        if not choices:
            return self.async_abort(reason="no_spots")
        if user_input is None:
            return self.async_show_form(step_id="remove_spot", data_schema=vol.Schema({
                vol.Required("spots"): sel.SelectSelector(sel.SelectSelectorConfig(
                    options=choices, multiple=True))}))
        opts = self._opts
        opts["spots"] = [s for s in opts["spots"] if s["id"] not in set(user_input["spots"])]
        return self._save(opts)

    # ---- thresholds ----
    async def _thresholds(self, step_id: str, user_input) -> ConfigFlowResult:
        key, cls, fields = THRESHOLDS[step_id]
        opts = self._opts
        current = {**cls().__dict__, **opts.get(key, {})}
        if user_input is None:
            return self.async_show_form(step_id=step_id, data_schema=vol.Schema({
                vol.Required(name, default=current[name]): s for name, s in fields.items()}))
        opts[key] = {k: (int(v) if isinstance(getattr(cls(), k), int) else float(v))
                     for k, v in user_input.items()}
        return self._save(opts)

    async def async_step_surf_settings(self, user_input=None) -> ConfigFlowResult:
        return await self._thresholds("surf_settings", user_input)

    async def async_step_mtb_settings(self, user_input=None) -> ConfigFlowResult:
        return await self._thresholds("mtb_settings", user_input)

    async def async_step_snorkel_settings(self, user_input=None) -> ConfigFlowResult:
        return await self._thresholds("snorkel_settings", user_input)

    async def async_step_ski_settings(self, user_input=None) -> ConfigFlowResult:
        return await self._thresholds("ski_settings", user_input)

    async def async_step_window_settings(self, user_input=None) -> ConfigFlowResult:
        return await self._thresholds("window_settings", user_input)

    # ---- trips & notifications ----
    async def async_step_trips(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts
        if user_input is None:
            cal = opts.get("calendar_entity")
            return self.async_show_form(step_id="trips", data_schema=vol.Schema({
                (vol.Optional("calendar_entity", default=cal) if cal else vol.Optional("calendar_entity")):
                    sel.EntitySelector(sel.EntitySelectorConfig(domain="calendar")),
                vol.Required("plan_time", default=opts.get("plan_time", DEFAULT_PLAN_TIME)):
                    sel.TimeSelector(),
            }))
        if user_input.get("calendar_entity"):
            opts["calendar_entity"] = user_input["calendar_entity"]
        else:
            opts.pop("calendar_entity", None)
        opts["plan_time"] = user_input["plan_time"]
        return self._save(opts)

    async def async_step_notifications(self, user_input=None) -> ConfigFlowResult:
        services = sorted(s for s in self.hass.services.async_services().get("notify", {})
                          if s.startswith("mobile_app_"))
        if not services:
            return self.async_abort(reason="no_mobile_app")
        opts = self._opts
        if user_input is None:
            default = opts.get("notify_service") if opts.get("notify_service") in services else services[0]
            return self.async_show_form(step_id="notifications", data_schema=vol.Schema({
                vol.Required("notify_service", default=default):
                    sel.SelectSelector(sel.SelectSelectorConfig(options=services))}))
        opts["notify_service"] = user_input["notify_service"]
        return self._save(opts)

    async def async_step_add_manual_trip(self, user_input=None) -> ConfigFlowResult:
        schema = vol.Schema({
            vol.Required("place"): str,
            vol.Required("activities", default=["surf"]): _activities_selector(),
            vol.Required("start"): sel.DateSelector(),
            vol.Required("end"): sel.DateSelector(),
        })
        if user_input is None:
            return self.async_show_form(step_id="add_manual_trip", data_schema=schema)
        start, end = date.fromisoformat(user_input["start"]), date.fromisoformat(user_input["end"])
        if end < start:
            return self.async_show_form(step_id="add_manual_trip",
                                        data_schema=self.add_suggested_values_to_schema(schema, user_input),
                                        errors={"end": "end_before_start"})
        opts = self._opts
        place = user_input["place"].strip()
        opts.setdefault("manual_trips", []).append({
            "id": f"manual_{slugify(place)}_{start.isoformat()}", "place": place,
            "title": f"{' + '.join(user_input['activities'])} – {place}",
            "activities": list(user_input["activities"]),
            "start": start.isoformat(), "end": end.isoformat()})
        return self._save(opts)

    async def async_step_remove_manual_trip(self, user_input=None) -> ConfigFlowResult:
        trips = self._opts.get("manual_trips", [])
        if not trips:
            return self.async_abort(reason="no_trips")
        if user_input is None:
            return self.async_show_form(step_id="remove_manual_trip", data_schema=vol.Schema({
                vol.Required("trips"): sel.SelectSelector(sel.SelectSelectorConfig(
                    options=[{"value": t["id"], "label": f"{t['place']} {t['start']}–{t['end']}"}
                             for t in trips], multiple=True))}))
        opts = self._opts
        opts["manual_trips"] = [t for t in trips if t["id"] not in set(user_input["trips"])]
        return self._save(opts)
