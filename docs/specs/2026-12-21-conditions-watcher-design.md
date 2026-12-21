# Conditions Watcher — design

Date: 2026-12-21
Status: draft, awaiting approval

## Intent and why

The owner (and the people they do activities with) want to stop checking
forecasts by hand. A Home Assistant integration watches the forecast for their
favourite spots and tells them **when** it is worth going: today for surfing and
mountain biking, later for skiing, snorkelling and more. At home in Iceland it
watches fixed spots. On a trip it watches wherever they are staying, for that
trip's activities.

They want to **see** it on an iPhone home-screen widget and a Home Assistant
dashboard, and **hear** about it through push notifications.

## Goals

- Score every daylight hour of the next 7 days, 0–100, for each spot and activity.
- Show it in Home Assistant: one sensor per spot and activity, plus a
  ready-made dashboard.
- Make it work as an iPhone widget through the Home Assistant Companion app,
  which shows sensor states.
- Push a notification through the Companion app when a good window is coming.
- Find trips in the user's Google Calendar (through Home Assistant's Google
  Calendar integration) and watch the trip location for the trip's
  activities. Spots can also be added by hand.
- Add a new activity type by writing one scoring module, with no rework
  elsewhere.

## Non-goals (for v1)

- Skiing, snorkelling and other activities. The design leaves room for them,
  but v1 ships with surf and MTB only.
- Tide-based scoring. The user didn't ask for it, and Open-Meteo's sea-level
  data is not a reliable tide table.
- Crowd levels, webcams, surf-report scraping or paid forecast APIs.
- A standalone app outside Home Assistant.

## Anti-goals (a failure even if it "works")

- **Alert spam.** If it pings often for marginal windows, the user will mute it.
  Alerts must be rare and worth acting on.
- **Night windows.** Recommending a window in the dark, which matters a lot in
  Icelandic winter.
- **Silent breakage.** If a forecast fetch fails, sensors go `unavailable`
  instead of showing stale "great" scores.
- Making the user edit YAML or code to change spots or thresholds.

## Constraints

- It runs inside the user's own Home Assistant and installs through HACS as a
  custom integration.
- Forecast data comes from Open-Meteo (free, no API key, non-commercial use):
  - Marine API: swell height, period and direction.
  - Forecast API: wind speed, gusts and direction; rain; temperature; soil
    moisture; daylight.
  - Geocoding API: turns trip place names into coordinates.
  - Known issue: swell variables can come back empty with the default model.
    Request an explicit wave model (e.g. `ncep_gfswave025`, falling back to
    `ecmwf_wam025`) and treat all-empty swell as "no data".
- The wave model grid is about 25 km, so swell is an offshore estimate, not a
  per-break measurement. That is acceptable, and the dashboard should not pretend
  otherwise.
- **iPhone widget:** the iOS Companion app shows entity state in widgets as an
  opt-in beta toggle. iOS decides how often widgets refresh, often every 15–30+
  minutes. That is fine for a forecast, but the widget is a glance and the push
  notification is the alert.
- Fetch politely: about one forecast refresh per hour per location, with
  locations within about 5 km sharing one fetch.

## Approaches considered

1. **Custom Home Assistant integration (chosen).** Everything runs inside Home
   Assistant: fetching, scoring, sensors, the dashboard and notifications.
   Nothing is hosted elsewhere, and it does not depend on Claude to keep
   running. The trade-off is that it can't be tested against the user's live
   Home Assistant before install, only against a test instance.
2. **Outside service with Home Assistant only displaying.** A Claude scheduled
   task or a small Vercel/Supabase app does the scoring and Home Assistant
   reads a JSON feed. Rules are easy to change by chat, but that is two systems
   to keep alive, and the dashboard breaks when the outside service does.
   Rejected for that reason.
3. **Existing apps (Windy alerts, Surfline, Trailforks).** Dropped: none of
   them do trail dryness or calendar-driven trips.

The user chose (1), with Home Assistant as the hub, after saying they want an
iPhone widget and a Home Assistant dashboard.

## Decided with the user

### Home spots (surf)

| Spot | Approx. location | Faces | Offshore wind from |
|---|---|---|---|
| Þorlákshöfn | 63.85 N, 21.38 W | S | N (roughly NW–NE) |
| Grindavík | 63.84 N, 22.43 W | S | N (roughly NW–NE) |
| Sandvík (Reykjanes) | 63.85 N, 22.71 W | W/SW | E (roughly NE–SE) |

The coordinates and offshore directions are the builder's starting values. The
user can edit them in the integration's settings.

### Surf: a "mellow" window

- Swell height between 1.0 and 2.0 m. The score is best in the middle and
  drops off near the edges.
- Wind: either calm (under about 10 km/h from any direction), or light offshore
  (up to about 20 km/h from the spot's offshore sector). Onshore or
  cross-shore wind over about 10 km/h rules the window out.
- Swell period of 8 s or more, so short choppy wind swell doesn't count as
  mellow. This is the builder's addition, raised in the conversation and not
  objected to.
- Daylight only.

### MTB (singletrack): trails dry, not too windy

- **Trail dryness is the main factor.** Recent rain is weighted toward the most
  recent hours: roughly under 5 mm in the last 48 h and no heavy downpour in
  the last 72 h. Forecast soil moisture is a second check.
- Each riding area has a **drying setting**: fast (sandy or volcanic, like
  Reykjanes), normal, or slow (clay). The setting shortens or stretches the
  rain look-back. The default is normal. For trip areas, the builder guesses it
  from the region, and the user can change it.
- No rain during the ride window.
- Wind: sustained under about 20 km/h and gusts under about 35 km/h are good.
  Sustained wind over 30 km/h rules the window out.
- Temperature only matters at the extremes: below about 2 °C or above about
  32 °C rules a window out.
- Daylight only.

### Trips

- Trips come from Google Calendar through Home Assistant's existing Google
  Calendar integration. The user picks which calendar entity in the settings.
- A trip is an event whose title names the activity, e.g. "Surf trip –
  Ericeira", "Bike trip – Mallorca" or "Surf + bike – Fuerteventura". The
  keywords are `surf` and `bike`/`mtb`/`ride`, case-insensitive. Mixed trips
  get both activities.
- The location comes from the event's location field, falling back to the
  place in the title, and is turned into coordinates by Open-Meteo geocoding.
- **Backup:** the user can add a trip by hand in the integration's settings
  (place, activities, dates).
- **Surf on a trip:** spots within about 30 km of the stay. **MTB on a trip:**
  the stay location itself as the riding area.
- On a trip, the user gets a daily plan instead of only threshold alerts: for
  each trip day, the best window per activity, e.g. "Wed: surf 08–11 at Praia
  do Norte (1.3 m, glassy); bike afternoon dry, 12 km/h wind."

### Where it shows up

- The integration is in Home Assistant.
- The phone widget is the Companion app widget on the iPhone home screen.
- Alerts are Companion app push notifications.
- The dashboard is in Home Assistant.

## Design

### Entities

Each spot and activity gets:

- `sensor.<spot>_<activity>_score_now`: score for the current hour, or the
  next daylight hour if it's dark.
- `sensor.<spot>_<activity>_next_good_window`: a short text state for the
  widget, e.g. `Sat 11–14 · 82`, or `None in 7 days`. Its attributes carry the
  start, end, peak score and the conditions behind it.
- Attributes on the score sensor hold the hourly 7-day scores and the inputs
  (swell, period, wind, gusts, direction, rain_48h, dryness), for the
  dashboard.

There is also a summary sensor, `sensor.conditions_best_next`: the single best
upcoming window across all active spots. It is meant for the one small widget
on the phone.

### Scoring

- There is one scoring module per activity with a common interface:
  `score(hour_inputs, spot_settings) -> (score 0–100, reasons[])`. Night hours
  score 0.
- A **good window** is 2 or more consecutive daylight hours scoring 70 or more.
  These are the builder's numbers, user-tunable.
- The reasons, such as "onshore 18 km/h" or "trails wet: 9 mm in 48 h", show on
  the dashboard and in notifications.

### Notifications (Companion app push)

- **At home:** notify when a good window first appears in the next 3 days, and
  again only if it gets clearly better (+10) or is cancelled. One push per
  window, not per forecast refresh. This timing was the user's choice.
- **On a trip:** one daily plan push at a set time each evening for the next
  day.
- The target is a `notify.mobile_app_*` service, picked in the settings.

### Dashboard

- A dashboard YAML ships with the integration and can be pasted in.
- It has a "best next window" header card.
- Each spot gets a card with its score now, its next good window, and a 7-day
  hourly score strip coloured red/amber/green, with night greyed out.
- An active trip, if there is one, shows at the top.
- It uses only built-in cards where possible. If a custom card is needed for
  the strip (e.g. apexcharts-card), that is called out in the install notes.

### Settings (UI, no YAML)

The integration is set up in Home Assistant's own settings screens:

- Add, edit and remove spots: name, coordinates, activities, offshore sector,
  drying setting.
- Edit thresholds per activity, with defaults as above.
- Pick the calendar entity for trips and the notification target.
- Add a manual trip.

## Builder's calls (user can override)

- Domain name `conditions_watcher`. Python, standard Home Assistant
  integration layout, published as a HACS custom repository.
- The "good window" definition is 2+ hours at a score of 70+.
- Swell and wind numbers come from the conversation. The exact score curves
  are the builder's.
- **Trip surf spots:** surf breaks tagged in OpenStreetMap (`sport=surfing`)
  within 30 km, else the nearest beaches. Offshore direction is estimated from
  the nearest coastline bearing. Auto-found spots are rougher than the home
  spots, and the user can pin real ones by hand.
- Daylight comes from Home Assistant's built-in sun calculations
  (`astral`), per spot.
- Tests use pytest with `pytest-homeassistant-custom-component`, against
  recorded Open-Meteo responses, plus a run in a throwaway Home Assistant
  container.

## Answered by the user

- **Alert timing:** ping as soon as a good window first appears in the
  forecast, up to 3 days out. Ping again only if it gets clearly better (+10)
  or is cancelled. No fixed evening or morning schedule at home.
- **Home MTB trails:** none for now. At home, v1 watches surf only. Bike
  alerts come from trips until the user adds riding areas in the settings.

## Left to the builder

- Internal module structure, caching, retry and backoff.
- Exact score curve shapes inside the agreed thresholds.
- Dashboard visual details.
