# Conditions Watcher Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A HACS-installable Home Assistant integration that scores surf and MTB conditions hour-by-hour for home spots and calendar trips, exposes them as sensors (dashboard + iPhone widget), and pushes a Companion-app notification when a good window appears.

**Architecture:** Pure-Python core (models, scoring, windows, trips, spot finder, alerts) with no Home Assistant imports, tested with plain pytest. A thin HA layer (coordinator, sensors, config/options flow) wires the core to Open-Meteo, the calendar entity, the notify service and storage, tested with `pytest-homeassistant-custom-component`.

**Tech Stack:** Python 3.13, Home Assistant 2026.x custom integration, aiohttp (HA's shared session), Open-Meteo Forecast/Marine/Geocoding APIs, OpenStreetMap Overpass API, pytest + pytest-asyncio + aioresponses + pytest-homeassistant-custom-component.

**Spec:** `docs/specs/2026-12-21-conditions-watcher-design.md`

## Global Constraints

- Domain `conditions_watcher`; code lives in `custom_components/conditions_watcher/`; single config entry.
- `manifest.json`: `"iot_class": "cloud_polling"`, `"config_flow": true`, `"dependencies": []`, `"after_dependencies": ["calendar", "notify"]`, no external `requirements` (HA ships aiohttp).
- `hacs.json` `"homeassistant": "2025.1.0"` minimum; tests run against the HA version pinned by the installed `pytest-homeassistant-custom-component`.
- Core modules (`models.py`, `settings.py`, `scoring/*`, `windows.py`, `trips.py`, `spot_finder.py` math, `alerts.py`) must not import `homeassistant`.
- All datetimes internally are timezone-aware UTC. User-facing text uses the spot's local time (`Spot.utc_offset_s`).
- Open-Meteo: no API key; `wind_speed_unit=kmh`; `timezone=auto`; `past_days=5`, `forecast_days=7`. Marine: request `models=ncep_gfswave025`, fall back to `ecmwf_wam025` if every swell value is null; if both are all-null, swell is "no data".
- Refresh interval 60 minutes. Spots whose coordinates round to the same 0.05° cell share one fetch.
- Defaults (spec values, all user-editable): surf `swell_min_m=1.0`, `swell_max_m=2.0`, `min_period_s=8`, `calm_kmh=10`, `offshore_max_kmh=20`, offshore half-width 45°; MTB `rain_limit_mm=5`, `wind_max_kmh=20`, `gust_max_kmh=35`, `wind_cutoff_kmh=30`, `temp_min_c=2`, `temp_max_c=32`; window `threshold=70`, `min_hours=2`; trip surf radius 30 km; alert look-ahead 72 h; improvement re-ping `+10`; trip plan time `19:00`.
- Home spots seeded by the setup step (checkbox, default on): Þorlákshöfn 63.85,-21.38 offshore 0°; Grindavík 63.84,-22.43 offshore 0°; Sandvík 63.85,-22.71 offshore 90°. All surf, drying "fast".
- Night hours always score 0. Fetch failure → that spot's entities `unavailable`, never stale scores.
- No YAML editing required of the user for spots, thresholds, trips or targets.

## Review Focus

1. **Partial nulls from Open-Meteo** (a few hours with `null` wind or swell): that hour scores 0 with reason `"no data"`, the rest of the series scores normally — Task 1 and Task 2 tests.
2. **Wind direction wraparound**: offshore centred on 0° and wind from 350° or 20° must count as offshore — Task 1 test.
3. **Window already in progress / at the forecast edge**: a run that started an hour ago is still the "next good window" (ongoing); a run that ends at the last forecast hour is still a window — Task 3 tests.
4. **Trips abroad show local times**: a trip in Portugal (UTC+0) vs Bali (UTC+8) — notification and day-plan times are in the spot's local time, not Home Assistant's timezone — Task 6 test.
5. **Trip whose place can't be geocoded**: no crash, the trip is skipped and a persistent notification tells the user which event failed and to add the location by hand — Task 7 test.

---

## File Structure

```
custom_components/conditions_watcher/
  __init__.py          # entry setup/unload, platform forwarding
  manifest.json
  const.py             # DOMAIN, defaults, keys
  models.py            # Spot, HourInputs, HourScore, Window, Trip, SpotResult
  settings.py          # SurfSettings, MtbSettings, WindowSettings + from_options()
  scoring/__init__.py  # ACTIVITIES registry
  scoring/base.py      # Activity protocol, angle helpers
  scoring/surf.py
  scoring/mtb.py
  windows.py           # find_good_windows, next_window
  openmeteo.py         # fetch_hours, geocode
  trips.py             # parse_trip_title, trip_from_event, trip_is_watched
  spot_finder.py       # find_trip_surf_spots, offshore_from_coastline
  alerts.py            # AlertTracker, format_window_alert, build_day_plan
  coordinator.py       # ConditionsCoordinator
  sensor.py
  config_flow.py
  strings.json, translations/en.json
dashboards/conditions.yaml
hacs.json, README.md, pyproject.toml, requirements_test.txt
tests/  (conftest.py, fixtures/*.json, test_*.py per module)
```

---

### Task 1: Scaffolding, models, settings, surf scoring

**Files:**
- Create: `pyproject.toml` (pytest config: `asyncio_mode = "auto"`, `testpaths = ["tests"]`), `requirements_test.txt` (`pytest-homeassistant-custom-component`, `aioresponses`), `custom_components/conditions_watcher/{__init__.py (empty for now), manifest.json, const.py, models.py, settings.py, scoring/__init__.py, scoring/base.py, scoring/surf.py}`, `tests/__init__.py`, `tests/conftest.py`
- Test: `tests/test_scoring_surf.py`

**Interfaces:**
- Produces (`models.py`, frozen dataclasses):
  - `Spot(id: str, name: str, lat: float, lon: float, activities: tuple[str, ...], offshore_from_deg: float | None = None, offshore_halfwidth_deg: float = 45, drying: Literal["fast","normal","slow"] = "normal", source: Literal["home","trip"] = "home", trip_id: str | None = None, utc_offset_s: int = 0)`
  - `HourInputs(time: datetime, is_daylight: bool, swell_height_m: float|None = None, swell_period_s: float|None = None, wind_kmh: float|None = None, gust_kmh: float|None = None, wind_from_deg: float|None = None, precip_mm: float|None = None, temp_c: float|None = None, soil_moisture: float|None = None)`
  - `HourScore(time: datetime, score: int, reasons: tuple[str, ...])`
- Produces (`settings.py`): `SurfSettings`, `MtbSettings`, `WindowSettings` dataclasses with the Global Constraints defaults; `Settings(surf, mtb, window)`; `Settings.from_options(options: dict) -> Settings` (missing keys → defaults).
- Produces (`scoring/base.py`): `angle_diff(a: float, b: float) -> float` (0–180); `class Activity(Protocol): key: str; emoji: str; def score_hours(self, hours: list[HourInputs], spot: Spot, settings: Settings) -> list[HourScore]; def describe(self, hour: HourInputs, spot: Spot, hours: list[HourInputs]) -> str`
- Produces (`scoring/__init__.py`): `ACTIVITIES: dict[str, Activity]` with `"surf"` (and `"mtb"` from Task 2).

Surf score algorithm (per hour, `score = round(100 * h * p * w)`, first failing rule gives score 0 and its reason):
- not daylight → 0 `"dark"`; any of swell height, period, wind speed, wind direction is None → 0 `"no data"`.
- height `h`: outside `[min, max]` → 0 (`"too small"`/`"too big"`); full band is the middle 60% (`min + 0.2·span` to `max − 0.2·span`, i.e. 1.2–1.8 m) → 1.0; linear from 0.6 at the edge to 1.0 at the band.
- period `p`: `< min_period_s` → 0 `"short-period wind swell"`; `< min_period_s + 2` → 0.8; else 1.0.
- wind `w`: `wind_kmh < calm_kmh` → 1.0 `"calm"`; offshore (`spot.offshore_from_deg` not None and `angle_diff(wind_from, offshore) <= halfwidth`) and `wind_kmh <= offshore_max_kmh` → 1.0 if `<= 0.75·offshore_max` else 0.85, reason `"light offshore"`; otherwise 0 with reason `"onshore {n} km/h"` or `"cross-shore {n} km/h"` (cross-shore when `angle_diff > halfwidth` and `< 135`, onshore when `>= 135`; with no offshore set, `"windy {n} km/h"`).

- [ ] **Step 1: Write the failing tests** in `tests/test_scoring_surf.py`, building a `Spot(id="grindavik", name="Grindavík", lat=63.84, lon=-22.43, activities=("surf",), offshore_from_deg=0)` and single-hour lists:

```python
def test_perfect_hour_scores_100():   # 1.5 m, 11 s, wind 5 km/h -> 100, "calm" in reasons
def test_light_offshore_wraps_around_north():  # wind_from 350 and 20, 15 km/h -> 100; 18 km/h -> 85
def test_onshore_kills_window():      # wind_from 180, 12 km/h -> 0, reasons == ("onshore 12 km/h",)
def test_cross_shore():               # wind_from 90, 12 km/h -> 0, "cross-shore 12 km/h"
def test_height_edges():              # 0.9 -> 0 "too small"; 2.1 -> 0 "too big"; 1.1 m 11 s calm -> 80
def test_short_period():              # 1.5 m, 7 s -> 0 "short-period wind swell"; 9 s -> 80
def test_dark_hour():                 # is_daylight False -> 0, ("dark",)
def test_null_inputs_score_zero_without_crash():  # wind_kmh None in hour 2 of 3 -> [100, 0, 100], hour 2 reasons ("no data",)
def test_settings_from_options_override():  # Settings.from_options({"surf": {"swell_max_m": 2.5}}).surf.swell_max_m == 2.5, swell_min_m == 1.0
```

- [ ] **Step 2: Set up and run tests to verify they fail**

Run: `python -m venv .venv && . .venv/bin/activate && pip install -r requirements_test.txt && pytest tests/test_scoring_surf.py -v`
Expected: FAIL (ImportError on `conditions_watcher.models`). `tests/conftest.py` must add the repo root to `sys.path` so `custom_components.conditions_watcher` imports.

- [ ] **Step 3: Implement** `models.py`, `settings.py`, `const.py` (`DOMAIN = "conditions_watcher"`, defaults, `HOME_SPOTS_ICELAND` list), `manifest.json` (Global Constraints, `"version": "0.1.0"`), `scoring/base.py`, `scoring/surf.py` (`SurfActivity`, `key="surf"`, `emoji="🏄"`), `scoring/__init__.py`. `SurfActivity.describe` returns e.g. `"1.4 m @ 11 s, light offshore 12 km/h"` or `"1.4 m @ 11 s, calm"`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_scoring_surf.py -v` — Expected: all PASS.

- [ ] **Step 5: Commit** — `git add -A && git commit -m "Add models, settings and surf scoring"`

---

### Task 2: MTB scoring (trail dryness + wind)

**Files:**
- Create: `custom_components/conditions_watcher/scoring/mtb.py`; Modify: `scoring/__init__.py` (register `"mtb"`)
- Test: `tests/test_scoring_mtb.py`

**Interfaces:**
- Consumes: Task 1 models, `Settings`, `Activity`.
- Produces: `MtbActivity` (`key="mtb"`, `emoji="🚵"`); `rain_lookback(hours: list[HourInputs], index: int, window_h: int) -> float | None` (sum of `precip_mm` over the `window_h` hours before `index`; None if any of those hours is missing).

Look-back hours by `spot.drying`: fast `(24, 36)`, normal `(48, 72)`, slow `(72, 120)` = (sum window, downpour window). The fetch supplies 5 past days, so slow fits.

MTB score (`score = round(100 * d * s * w)`, first failing rule → 0):
- dark → 0 `"dark"`; precip/wind/gust/temp None, or look-back None → 0 `"no data"`.
- `precip_mm > 0.2` this hour → 0 `"raining"`.
- `temp_c < temp_min_c` → 0 `"too cold"`; `> temp_max_c` → 0 `"too hot"`.
- any hour in the downpour window with `precip_mm >= 4` → 0 `"downpour {n}h ago"`.
- dryness `d` from look-back sum `r`: `r <= 0.4·rain_limit` → 1.0; `r <= rain_limit` → linear 1.0 → 0.5; `r > rain_limit` → 0, reason `"trails wet: {r:.0f} mm in {window}h"`.
- soil `s`: `soil_moisture > 0.40` → 0.6 with reason `"ground saturated"`, else 1.0 (None → 1.0).
- wind `w`: `wind_kmh > wind_cutoff_kmh` → 0 `"too windy {n} km/h"`; `wind_kmh <= wind_max_kmh` → 1.0 else linear 1.0 → 0.5 between max and cutoff; then `gust_kmh > gust_max_kmh` → `w *= 0.7` with reason `"gusts {n} km/h"`.

- [ ] **Step 1: Write the failing tests** — a helper builds 6 past days of hourly `HourInputs` with a given rain profile, then scores the last hour (daylight, 8 °C, wind 10, gust 18):

```python
def test_dry_week_scores_100()
def test_wet_trails_normal_drying():     # 6 mm spread over last 48 h -> 0, reason "trails wet: 6 mm in 48h"
def test_same_rain_fast_drying_ok():     # same 6 mm but all 30-48 h ago, drying="fast" -> 100
def test_partial_dryness():              # 3.5 mm in 48 h, normal -> 75
def test_recent_downpour():              # one 5 mm hour 60 h ago, normal -> 0 "downpour 60h ago"
def test_raining_now()                   # precip 0.5 -> 0 "raining"
def test_wind_cutoff_and_gusts():        # wind 31 -> 0; wind 25 gust 20 -> 75; wind 10 gust 40 -> 70
def test_temperature_extremes()          # 1 °C -> 0 "too cold"; 33 °C -> 0 "too hot"
def test_missing_lookback_is_no_data():  # only 10 past hours available -> 0 "no data"
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_scoring_mtb.py -v` → FAIL (ImportError).
- [ ] **Step 3: Implement** `scoring/mtb.py` as above. `describe` returns e.g. `"trails dry (2 mm/48h), wind 12 km/h"`.
- [ ] **Step 4: Run to verify pass** — `pytest tests/test_scoring_mtb.py tests/test_scoring_surf.py -v` → PASS.
- [ ] **Step 5: Commit** — `git commit -am "Add MTB trail-dryness scoring"` (add new files first).

---

### Task 3: Good-window detection

**Files:**
- Create: `custom_components/conditions_watcher/windows.py`; Modify: `models.py` (add `Window`)
- Test: `tests/test_windows.py`

**Interfaces:**
- Produces: `Window(spot_id: str, activity: str, start: datetime, end: datetime, peak: int, summary: str)` (end exclusive, UTC).
- Produces: `find_good_windows(scores: list[HourScore], inputs: list[HourInputs], spot: Spot, activity: Activity, settings: WindowSettings, now: datetime) -> list[Window]` — runs of consecutive hours with `score >= threshold`, length `>= min_hours`, ignoring runs that ended before `now`; `summary = activity.describe(peak hour input, spot, inputs)`.
- Produces: `next_window(windows: list[Window], now: datetime) -> Window | None` — the earliest window whose `end > now`, so an ongoing window counts.

- [ ] **Step 1: Write the failing tests** (`now = 2026-12-21T10:30Z`, a stub activity whose `describe` returns `"stub"`):

```python
def test_run_of_three_is_one_window():   # scores [0,80,90,75,0] at 09..13 -> one window 10:00–13:00, peak 90
def test_single_hour_ignored():          # [0,95,0] -> []
def test_gap_splits_windows():           # [80,80,0,80,80] -> two windows
def test_ongoing_window_is_next():       # window 09:00–12:00 with now 10:30 -> next_window returns it
def test_past_window_dropped():          # window 06:00–08:00 -> not returned
def test_window_at_forecast_end():       # last two hours of series >= 70 -> window ends at last hour + 1h
def test_threshold_from_settings():      # threshold 85: [80,90,90] -> window starts at the 90s
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_windows.py -v` → FAIL.
- [ ] **Step 3: Implement** `windows.py` and `Window`.
- [ ] **Step 4: Run to verify pass** — `pytest tests -v` → PASS.
- [ ] **Step 5: Commit** — `"Add good-window detection"`.

---

### Task 4: Open-Meteo client

**Files:**
- Create: `custom_components/conditions_watcher/openmeteo.py`, `tests/fixtures/forecast_grindavik.json`, `tests/fixtures/marine_grindavik.json`, `tests/fixtures/marine_all_null.json`, `tests/fixtures/geocode_ericeira.json`, `tests/fixtures/geocode_empty.json`, `scripts/record_fixtures.py`
- Test: `tests/test_openmeteo.py`

**Interfaces:**
- Produces: `class OpenMeteoError(Exception)`.
- Produces: `async def fetch_hours(session: aiohttp.ClientSession, lat: float, lon: float, need_marine: bool) -> tuple[list[HourInputs], int]` — returns merged hourly inputs (UTC, sorted) and `utc_offset_seconds`. Forecast URL `https://api.open-meteo.com/v1/forecast`, hourly `precipitation,temperature_2m,wind_speed_10m,wind_gusts_10m,wind_direction_10m,soil_moisture_0_to_1cm,is_day`. Marine URL `https://marine-api.open-meteo.com/v1/marine`, hourly `swell_wave_height,swell_wave_period,swell_wave_direction`, with the model fallback from Global Constraints. `is_daylight = is_day == 1`. Use `timeformat=unixtime` so times parse unambiguously. HTTP error, timeout (20 s) or malformed JSON → `OpenMeteoError`.
- Produces: `async def geocode(session, place: str) -> tuple[float, float, str] | None` — `https://geocoding-api.open-meteo.com/v1/search?name=…&count=1`; if no result and `place` has a comma, retry with the text before the first comma; returns `(lat, lon, display_name)`.

- [ ] **Step 1: Record fixtures.** Write `scripts/record_fixtures.py` (plain aiohttp, run once) and run it: `python scripts/record_fixtures.py tests/fixtures`. Expected: the five JSON files exist (`marine_all_null.json` is hand-edited from the real one with all swell values set to null). If the API host is blocked from this environment, say so and hand-write minimal fixtures with the documented response shape.
- [ ] **Step 2: Write the failing tests** using `aioresponses`:

```python
async def test_merges_forecast_and_marine():   # len == 288 (5 past + 7 forecast days), first item tz is UTC, swell present
async def test_falls_back_to_second_wave_model():  # first marine call all-null, second real -> swell present; assert both URLs called with models=ncep_gfswave025 then ecmwf_wam025
async def test_all_null_swell_is_no_data():    # both all-null -> every swell_height_m is None, no exception
async def test_no_marine_when_not_needed():    # need_marine=False -> marine URL never called
async def test_http_error_raises():            # 500 -> OpenMeteoError
async def test_geocode_retries_without_country():  # "Ericeira, Portugal" empty then "Ericeira" hit -> (38.96, -9.41, "Ericeira")
async def test_geocode_unknown_returns_none()
```

- [ ] **Step 3: Run to verify fail** — `pytest tests/test_openmeteo.py -v` → FAIL.
- [ ] **Step 4: Implement** `openmeteo.py`.
- [ ] **Step 5: Run to verify pass** — `pytest tests -v` → PASS.
- [ ] **Step 6: Commit** — `"Add Open-Meteo client with recorded fixtures"`.

---

### Task 5: Trips and trip surf-spot finder

**Files:**
- Create: `custom_components/conditions_watcher/trips.py`, `custom_components/conditions_watcher/spot_finder.py`, `tests/fixtures/overpass_surf_ericeira.json`, `tests/fixtures/overpass_beaches.json`, `tests/fixtures/overpass_coastline.json`
- Test: `tests/test_trips.py`, `tests/test_spot_finder.py`

**Interfaces:**
- Produces (`models.py`): `Trip(id: str, title: str, place: str, activities: frozenset[str], start: date, end: date, source: Literal["calendar","manual"])` (end inclusive).
- Produces (`trips.py`):
  - `parse_trip_title(title: str) -> tuple[frozenset[str], str] | None` — the title must split on the first ` – `, ` - ` or `:` into `(activity part, place part)`. The activity part maps `\bsurf` → `"surf"` and `\b(bike|biking|mtb|ride|riding)\b` → `"mtb"`, case-insensitive. No activity or no separator → None.
  - `trip_from_event(uid: str, summary: str, location: str | None, start: date, end_exclusive: date) -> Trip | None` — place = `location` if non-empty, else the title's place part.
  - `trip_is_watched(trip: Trip, today: date) -> bool` — True from `start − 7 days` through `end`.
  - `trip_is_on(trip: Trip, day: date) -> bool`.
- Produces (`spot_finder.py`):
  - `offshore_from_coastline(lat: float, lon: float, coastline_ways: list[list[tuple[float, float]]]) -> float | None` — find the nearest coastline segment. OSM coastlines run with land on the left, so the sea-facing bearing is `segment_bearing + 90`, and offshore wind comes from `segment_bearing − 90` (mod 360). No ways → None.
  - `async def find_trip_surf_spots(session, trip: Trip, lat: float, lon: float, radius_km: float = 30, limit: int = 3) -> list[Spot]` — Overpass (`https://overpass-api.de/api/interpreter`, 25 s timeout) for `sport=surfing` nodes/ways in the radius. If there are none, use `natural=beach`. Pick the nearest `limit`, dropping any within 2 km of one already chosen. Each gets a coastline query (1 km around) for `offshore_from_deg`, `drying="normal"`, `source="trip"`, `trip_id=trip.id`, and id `f"trip_{slug(trip.place)}_{n}"`. Name comes from the OSM `name` tag, else `f"{trip.place} beach {n}"`. On Overpass failure, return `[]` and log a warning.

- [ ] **Step 1: Write the failing tests:**

```python
def test_parse_surf_trip():         # "Surf trip – Ericeira" -> ({"surf"}, "Ericeira")
def test_parse_mixed():             # "Surf + bike – Fuerteventura" -> ({"surf","mtb"}, "Fuerteventura")
def test_parse_bike_hyphen():       # "MTB trip - Finale Ligure" -> ({"mtb"}, "Finale Ligure")
def test_ignores_non_trips():       # "Ride to airport" -> None; "Dentist – town" -> None
def test_location_field_wins():     # location "Rua X, Ericeira, Portugal" -> place is the location
def test_all_day_end_is_exclusive():  # start 2027-02-03, end_exclusive 2027-02-11 -> end 2027-02-10
def test_watched_from_week_before():  # watched on 2027-01-27, not on 2027-01-26, watched on end day, not after
def test_offshore_from_east_west_coastline():  # way running west->east (land north): offshore_from == 0 (north)
def test_offshore_from_north_south_coastline():  # way running north->south (land east, sea west): offshore_from == 90
async def test_finds_tagged_surf_spots():   # overpass_surf fixture -> 3 spots, ids trip_ericeira_1..3, offshore set
async def test_falls_back_to_beaches():     # empty surf result -> beach fixture used
async def test_overpass_failure_returns_empty():  # 504 -> []
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_trips.py tests/test_spot_finder.py -v` → FAIL.
- [ ] **Step 3: Record Overpass fixtures** with `scripts/record_fixtures.py` (extend it) for Ericeira 38.96,-9.41, or hand-write them if Overpass is blocked.
- [ ] **Step 4: Implement** `trips.py`, `spot_finder.py`, `Trip`.
- [ ] **Step 5: Run to verify pass** — `pytest tests -v` → PASS.
- [ ] **Step 6: Commit** — `"Add trip parsing and trip surf-spot finder"`.

---

### Task 6: Alert tracker, messages and trip day plan

**Files:**
- Create: `custom_components/conditions_watcher/alerts.py`
- Test: `tests/test_alerts.py`

**Interfaces:**
- Consumes: `Window`, `Spot`, `Trip`, `ACTIVITIES`.
- Produces:
  - `SentAlert(spot_id: str, activity: str, start: datetime, end: datetime, peak: int)`, with `to_dict()` / `from_dict()` for storage.
  - `AlertEvent(kind: Literal["new","improved","cancelled"], window: Window | None, sent: SentAlert)`.
  - `class AlertTracker`, built with `AlertTracker(sent: list[SentAlert])`, has:
    - `update(windows: list[Window], now: datetime, lookahead_h: int = 72, improve_by: int = 10) -> list[AlertEvent]`. A current window matches a sent alert when spot and activity match and their time ranges overlap. Events:
      - **new:** an unmatched window with `start < now + lookahead`.
      - **improved:** a match with `peak >= sent.peak + improve_by`. The stored peak is then updated.
      - **cancelled:** a sent alert with `start > now` and no matching window.
      - Sent alerts with `end <= now` are dropped silently. Matches move the stored start and end to the current window.
    - `sent` property, a `list[SentAlert]`.
  - `format_window_alert(event: AlertEvent, spot: Spot) -> tuple[str, str]` returns (title, message) in the spot's local time:
    - new: title `"🏄 Grindavík: Sat 11–14"`, message `"Sat 11:00–14:00 · score 82 · 1.4 m @ 11 s, light offshore 12 km/h"`
    - improved: title prefix `"⬆️ "`
    - cancelled: title `"❌ Grindavík: Sat 11–14 is off"`
  - `build_day_plan(trip: Trip, day: date, windows: list[Window], spots: dict[str, Spot]) -> tuple[str, str]` returns a title like `"Ericeira plan · Wed 3 Feb"` and one line per trip activity, using the best-peak window on that local day. For example: `"🏄 surf 08–11 at Praia do Norte (1.3 m @ 12 s, calm)"`; `"🚵 bike 13–16 (trails dry (1 mm/48h), wind 12 km/h)"`; with no window, `"🚵 bike: nothing good"`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_new_window_fires_once():          # update twice with same windows -> 1 event then []
def test_shifted_window_is_same_alert():   # 11–14 then 12–15 -> no new event
def test_beyond_lookahead_waits():         # window starts in 80 h -> []; later within 72 h -> "new"
def test_improved_by_ten():                # peak 75 -> 84: [] ; 75 -> 85: "improved"
def test_cancelled_when_gone():            # sent future window disappears -> "cancelled"
def test_past_alert_dropped_silently():    # sent window ended -> no event, removed from .sent
def test_roundtrip_storage():              # AlertTracker([SentAlert.from_dict(s.to_dict())]) behaves identically
def test_alert_text_uses_spot_local_time():  # window 03:00–06:00Z, spot utc_offset_s=28800 -> title has "11–14"
def test_day_plan_mixed_trip():            # surf + mtb windows on one day -> two lines, best surf spot chosen
def test_day_plan_nothing_good()
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_alerts.py -v` → FAIL.
- [ ] **Step 3: Implement** `alerts.py`.
- [ ] **Step 4: Run to verify pass** — `pytest tests -v` → PASS.
- [ ] **Step 5: Commit** — `"Add alert tracker and notification text"`.

---

### Task 7: Coordinator (fetch, score, trips, notify, persist)

**Files:**
- Create: `custom_components/conditions_watcher/coordinator.py`; Modify: `__init__.py`, `models.py` (add `ActivityResult`, `SpotResult`, `ConditionsData`)
- Test: `tests/test_coordinator.py`

**Interfaces:**
- Produces (`models.py`):
  - `ActivityResult(scores: list[HourScore], windows: list[Window])`
  - `SpotResult(spot: Spot, inputs: list[HourInputs], activities: dict[str, ActivityResult], error: str | None)`
  - `ConditionsData(spots: dict[str, SpotResult], active_trips: list[Trip], best: Window | None)`
- Produces: `class ConditionsCoordinator(DataUpdateCoordinator[ConditionsData])`, built with `(hass, entry)`, `update_interval=timedelta(minutes=60)`. `_async_update_data` does the following:
  1. **Settings and home spots:** read `Settings.from_options(entry.options)` and the home spots from `entry.options["spots"]`.
  2. **Trips:** if `entry.options.get("calendar_entity")` is set, call `calendar.get_events` with `return_response=True`, from today to 30 days ahead. Parse each event with `trip_from_event`, add `entry.options["manual_trips"]`, and keep only trips where `trip_is_watched` is true.
  3. **Trip spots:**
     - Geocoding and spot finding results are cached by trip id in the store, so they run once per trip.
     - If a trip can't be geocoded, call `persistent_notification.async_create` with `notification_id=f"{DOMAIN}_trip_{trip.id}"`. The message names the event title and asks the user to add the location by hand. Then skip the trip.
     - For MTB trips, add one `Spot` at the geocoded point (`id=f"trip_{slug}_ride"`, activities `("mtb",)`, drying `"normal"`).
  4. **Forecasts:** fetch each 0.05° cell once with `fetch_hours`, where `need_marine` is true if any spot in the cell surfs. Set `utc_offset_s` on each spot. If one spot fails, that spot gets `SpotResult.error` set. If every spot fails, raise `UpdateFailed`.
  5. **Scoring:** score every spot and activity, then run `find_good_windows`.
  6. **Alerts:**
     - Feed windows into `AlertTracker`. At home, that is home-spot windows only, and home alerts are muted while a trip is on today.
     - Send each event through `notify.<entry.options["notify_service"]>` with title and message. If no notify service is set, skip sending but still track.
     - Save the tracker to the `Store(hass, 1, f"{DOMAIN}.state")` key `"sent_alerts"`.
  7. **Trip day plan:**
     - Uses `async_track_time_change` at `plan_time`, by default 19:00 in Home Assistant's local time.
     - For each trip where `trip_is_on(trip, tomorrow)` is true, send `build_day_plan` for tomorrow.
  8. **Best window:** `best` is the soonest-starting window with peak at least the threshold, across all active spots.
- `__init__.py`: `async_setup_entry` creates the coordinator, calls `async_config_entry_first_refresh` and forwards to `Platform.SENSOR`. An options update listener reloads the entry. `async_unload_entry` undoes this.

- [ ] **Step 1: Write the failing tests** with `MockConfigEntry`, `aioresponses` fixtures and a mocked `calendar.get_events` and `notify` service (`async_mock_service`):

```python
async def test_home_spots_scored(hass):            # 3 Iceland spots -> data.spots has 3 SpotResults with surf ActivityResult
async def test_shared_cell_fetched_once(hass):     # two spots 1 km apart -> forecast URL called once
async def test_one_spot_failure_isolated(hass):    # one cell 500 -> that SpotResult.error set, others fine
async def test_all_fail_raises_update_failed(hass)
async def test_new_window_sends_one_notification(hass):  # two refreshes -> notify called once, title starts "🏄"
async def test_restart_does_not_repeat_alert(hass):      # reload entry with stored state -> notify not called again
async def test_calendar_trip_adds_trip_spots(hass):      # event "Surf + bike – Ericeira" -> trip surf spots + trip_ericeira_ride
async def test_unknown_trip_place_notifies_user(hass):   # geocode empty -> persistent notification created, no exception
async def test_home_alerts_muted_during_trip(hass)
async def test_day_plan_sent_at_plan_time(hass):         # async_fire_time_changed to 19:00 day before trip -> notify called with plan title
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_coordinator.py -v` → FAIL.
- [ ] **Step 3: Implement** the coordinator and `__init__.py`.
- [ ] **Step 4: Run to verify pass** — `pytest tests -v` → PASS.
- [ ] **Step 5: Commit** — `"Add coordinator wiring forecasts, trips and alerts"`.

---

### Task 8: Sensors

**Files:**
- Create: `custom_components/conditions_watcher/sensor.py`
- Test: `tests/test_sensor.py`

**Interfaces:**
- Consumes: `ConditionsCoordinator`, `ConditionsData`.
- Produces entities, all `CoordinatorEntity`, with `unique_id = f"{entry.entry_id}_{spot.id}_{activity}_{kind}"`:
  - `…_score_now`:
    - State is the int 0–100 for the current hour, or for the next daylight hour if it's dark. Unit `"pts"`, `state_class` measurement.
    - Attributes: `forecast` (a list of `{"t": iso_utc, "s": score}` for the next 7 days) and `reasons`.
    - It also carries the current inputs: `swell_m`, `period_s`, `wind_kmh`, `gust_kmh`, `wind_from`, `rain_48h_mm`, `drying`.
  - `…_next_good_window`:
    - State is text like `"Sat 11–14 · 82"` in the spot's local time, or `"None in 7 days"`.
    - Attributes: `start`, `end`, `peak`, `summary`, `spot`, `activity`.
  - `sensor.conditions_best_next` (unique id `f"{entry.entry_id}_best_next"`) uses the same text format, prefixed with spot name and emoji, e.g. `"🏄 Grindavík Sat 11–14 · 82"`.
- `available` is False when the spot's `SpotResult.error` is set or the coordinator's last update failed.
- When an update adds new trip spots, add their entities with `async_add_entities`. Remove entities for spots that are gone from the entity registry, so finished trips don't leave dead sensors behind.

- [ ] **Step 1: Write the failing tests:**

```python
async def test_entities_created_per_spot_activity(hass):  # 3 home surf spots -> 6 spot sensors + best_next
async def test_score_now_skips_to_daylight(hass):          # freeze time at night -> state equals first daylight hour score
async def test_next_window_text_local_time(hass):          # state "Sat 11–14 · 82"-style string matches fixture-derived window
async def test_unavailable_on_spot_error(hass)
async def test_trip_entities_added_and_removed(hass):      # trip appears -> new entities; trip ends -> removed from registry
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_sensor.py -v` → FAIL.
- [ ] **Step 3: Implement** `sensor.py`.
- [ ] **Step 4: Run to verify pass** — `pytest tests -v` → PASS.
- [ ] **Step 5: Commit** — `"Add sensors for score, next window and best window"`.

---

### Task 9: Config flow and options (UI, no YAML)

**Files:**
- Create: `custom_components/conditions_watcher/config_flow.py`, `strings.json`, `translations/en.json`
- Test: `tests/test_config_flow.py`

**Interfaces:**
- Produces the user step. Its only field is `add_iceland_spots: bool = True`, and it creates the entry titled `"Conditions Watcher"` with `options = {"spots": [...seeded...], "manual_trips": [], "surf": {}, "mtb": {}, "window": {}}`. It aborts with `single_instance_allowed` if an entry already exists.
- Produces an options flow menu with these steps:
  - `add_spot`: name, a location selector (lat/lon), activities as a multi-select of `surf` and `mtb`, offshore direction as a select (N, NE, E, SE, S, SW, W, NW or none, mapped to degrees), and drying.
  - `edit_spot`: pick a spot, then the same form prefilled.
  - `remove_spot`.
  - `surf_settings`, `mtb_settings` and `window_settings`: number selectors with the defaults.
  - `trips`: a `calendar_entity` entity selector for the calendar domain (optional) and `plan_time` as a time selector.
  - `notifications`: `notify_service`, a select built from `hass.services.async_services()["notify"]` keys that start with `mobile_app_`.
  - `add_manual_trip`: place, activities, start and end dates.
  - `remove_manual_trip`.
- Spot ids are `slugify(name)`. If the slug is already taken, `_2` is appended.

- [ ] **Step 1: Write the failing tests:**

```python
async def test_user_step_seeds_iceland_spots(hass):   # options["spots"] names == ["Þorlákshöfn","Grindavík","Sandvík"], ids ascii slugs
async def test_user_step_without_seed(hass)           # spots == []
async def test_single_instance(hass)
async def test_add_and_remove_spot(hass)
async def test_edit_surf_thresholds(hass):            # swell_max 2.5 saved -> Settings.from_options reads 2.5
async def test_notify_choices_only_mobile_app(hass):  # register notify.mobile_app_iphone and notify.persistent -> only mobile_app_iphone offered
async def test_add_manual_trip(hass)
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_config_flow.py -v` → FAIL.
- [ ] **Step 3: Implement** `config_flow.py` and the strings.
- [ ] **Step 4: Run to verify pass** — `pytest tests -v` → PASS.
- [ ] **Step 5: Commit** — `"Add config and options flows"`.

---

### Task 10: Dashboard, HACS packaging, README, live smoke test

**Files:**
- Create: `dashboards/conditions.yaml`, `hacs.json`, `README.md`, `scripts/smoke_config/configuration.yaml`
- Test: manual smoke run (below)

**Interfaces:**
- Consumes the entity ids from Task 8.
- `dashboards/conditions.yaml` is a dashboard view that uses built-in cards only:
  - **Header:** a `tile` for `sensor.conditions_best_next`.
  - **Trip:** a conditional `markdown` card shown during an active trip.
  - **Spots:** one `entities` + `markdown` card per spot and activity. The markdown renders a 7-day strip from the `forecast` attribute as 3-hour blocks: 🟩 ≥70, 🟨 40–69, 🟥 <40, ⬛ night. Each day is a row, labelled in local time.
  - Spot entity ids for the seeded spots are written out. A comment explains how to copy a block for new spots.
- `hacs.json`: `{"name": "Conditions Watcher", "homeassistant": "2025.1.0", "render_readme": true}`.
- `README.md` covers:
  - install through HACS as a custom repository
  - setup
  - the trip title rule: "Activity – Place", with examples
  - adding the dashboard
  - **iPhone widget:** in the Companion app, Settings → Companion app → Widgets → Create widget, add `sensor.conditions_best_next`, and turn on the entity-state toggle (beta). iOS controls refresh, so expect 15–30+ min; tap to refresh.
  - known limits: the 25 km wave grid, auto-found trip spots are rough, and Open-Meteo is for non-commercial use

- [ ] **Step 1: Run the full suite** — `pytest tests -v` → all PASS.
- [ ] **Step 2: Smoke test in a real Home Assistant.** Run `hass -c scripts/smoke_config` in the venv (the config symlinks `custom_components`) with `--skip-pip`. Then use the REST API, with a long-lived token created through onboarding or the auth API script, to add the integration through the config-flow endpoints. After the first refresh, check that `GET /api/states/sensor.conditions_best_next` returns 200 with a state, and that 7 `sensor.*conditions*` / spot sensors exist. If Open-Meteo is reachable from here, this uses live data; if not, record that the live check was blocked.
- [ ] **Step 3: Validate dashboard YAML parses** — `python -c "import yaml,sys; yaml.safe_load(open('dashboards/conditions.yaml'))"` → no error.
- [ ] **Step 4: Commit** — `"Add dashboard, HACS packaging and README"`.
