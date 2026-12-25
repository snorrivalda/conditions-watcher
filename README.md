# Conditions Watcher

A Home Assistant integration that watches the forecast for your **surf**,
**mountain-bike**, **snorkel / free-diving** and **ski** spots, scores every daylight hour for the next 7 days, and
pings your phone when a good window shows up.

- **At home:** watches your saved spots. Setup offers Þorlákshöfn, Grindavík and
  Sandvík for surf; Grindavík, Straumsvík and Hvalfjörður for snorkelling;
  Bláfjöll and Skálafell for skiing; and Heiðmörk, Esja, Úlfarsfell and Hengill
  for mountain biking.
- **On trips:** reads trips from your calendar and watches spots near where you're
  staying. Every evening during a trip, you get a plan for the next day.
- **Shows up as:** sensors for a dashboard and an iPhone widget, plus push
  notifications through the Home Assistant Companion app.

Forecasts come from [Open-Meteo](https://open-meteo.com) (free, no key, for
non-commercial use). Surf spots near trips come from OpenStreetMap.

## What counts as good

**Surf (mellow)**
- Swell from 1–2 m, with a period of at least 8 s.
- Wind is either calm (under 10 km/h) or light offshore (up to 20 km/h blowing
  from land to sea).

**Mountain bike (singletrack)**
- The trails are dry: under 5 mm of rain in the last 48 h, and no downpour in the
  last 72 h. Fast-draining ground uses shorter look-backs, and clay uses longer ones.
- It isn't raining.
- Wind is under 20 km/h and gusts are under 35 km/h. Anything over 30 km/h is a
  no-go.
- The temperature is between 2 and 32 °C.

**Snorkel and free diving**
- Every spot needs daylight and no rain.
- **Warm water** (trips):
  - Waves under 0.5 m.
  - Wind under 15 km/h, with gusts under 25 km/h.
  - Air at least 22 °C.
  - Sun preferred: overcast lowers the score but doesn't rule the hour out.
- **Cold water** (home, drysuit days, perfect only):
  - Waves under 0.3 m.
  - Wind at most 8 km/h for a full score. Over 12 km/h rules it out.
  - At most 30% cloud for a full score. Over 60% rules it out.
  - Under 5 mm of rain in the last 48 h, because runoff clouds the water.
  - Air at least 5 °C.
  - A day that's slightly off on two of these counts is already below the ping
    line.
- **Sheltered** spots, like the Hvalfjörður fjord, ignore the open-sea wave
  forecast and use wind as the measure of calm water.
- Sea temperature is shown, but it doesn't count toward the score.

**Resort skiing**
- It's ruled out if:
  - it's raining
  - there's less than 20 cm of snow on the ground
  - it's warmer than +3 °C (slush)
  - sustained wind is over 40 km/h, since the lifts likely stop
- Wind under 25 km/h, with gusts under 40 km/h, scores best.
- Low cloud over 70% means flat light, and lowers the score a lot.
- Below −15 °C, or while it's snowing hard, the score drops a bit.
- A clear calm day scores 85. A **powder day** scores 100, which needs 5 cm or
  more of fresh snow in the last 48 h before the clear calm day.
- The forecast can't tell whether the lifts are open, so every ski ping ends with
  "check the resort is open".

Night hours never count. A **good window** is at least 2 hours in a row scoring
70 or more out of 100. You can change every number under *Settings → Devices &
services → Conditions Watcher → Configure*.

## Install

1. In HACS, go to ⋮ → **Custom repositories**, add
   `https://github.com/snorrivalda/conditions-watcher`, and pick the type
   **Integration**.
2. Install **Conditions Watcher** and restart Home Assistant.
3. Go to *Settings → Devices & services → Add integration → Conditions Watcher*.
4. Open **Configure** and set up the rest:
   - **Notifications:** pick your iPhone. You need the Companion app signed in.
   - **Trips:** pick the calendar your trips are in. If your trips are in Google
     Calendar, set up Home Assistant's Google Calendar integration first.
   - **Add a spot**, edit spots, and change thresholds.

## Trips

To make an event a trip, title it **"Activity – Place"**:

| Event title | Watches |
|---|---|
| `Surf trip – Ericeira` | surf breaks within 30 km |
| `Bike trip – Finale Ligure` | riding at the stay location |
| `Surf + bike – Fuerteventura` | both |
| `Snorkel trip – Tenerife` | snorkel or dive sites (else beaches) within 30 km |
| `Surf + dive – Bali` | surf and snorkel |
| `Ski trip – Chamonix` | skiing at the stay location |
| `MTB: Whistler` | riding |

- **Place:** if the event's **location** field is filled in, that is used as the
  place. Otherwise the place comes from the title.
- **Timing:** trip spots appear a week before the trip, so you can see what's
  coming.
- **Notifications on a trip:** you get a plan at 19:00 each evening for the next
  day, and home-spot pings pause.
- **Trips not in your calendar:** add them under **Configure → Add a trip by hand**.

If a place can't be found, you get a notification in Home Assistant. Put a town
name in the event's location field.

## Notifications

You get a push the moment a good window first appears, up to 3 days ahead. You
only hear about that window again if it gets clearly better (+10) or drops out of
the forecast. There's one ping per window, not one per forecast update.

## Dashboard

1. Go to **Settings → Dashboards → Add dashboard → New dashboard from scratch**,
   name it *Conditions*, and open it.
2. Go to **✏️ Edit → ⋮ → Raw configuration editor**, select everything and delete it.
3. Open [`dashboards/conditions-paste.json`](https://raw.githubusercontent.com/snorrivalda/conditions-watcher/main/dashboards/conditions-paste.json),
   select all, copy, paste it into the editor, then **Save**.

The paste file is one line of JSON, which the editor accepts as YAML, so there's no
indentation to get wrong. [`dashboards/conditions.yaml`](dashboards/conditions.yaml)
is the same view in readable YAML if you want to edit it.

Each spot gets a card showing its next good window, the score right now and why,
and a 7-day strip in local time. Each block in the strip is 3 hours:

- 🟩 good
- 🟨 maybe
- 🟥 no
- ⬛ dark

It uses only built-in cards.

## iPhone widget

1. In the Companion app, go to **Settings → Companion app → Widgets → Create
   widget**.
2. Add `sensor.conditions_best_next`, which shows something like
   `🏄 Grindavík Sat 11–14 · 82`.
3. Turn on **Show entity state** (currently a beta option), then add the widget
   to your home screen.

iOS decides how often widgets refresh, often every 15–30 minutes or more. Tap the
widget to refresh it. The push notification is what tells you to go.

## Sensors

| Entity | State |
|---|---|
| `sensor.<spot>_<surf\|mtb\|snorkel\|ski>_score_now` | 0–100 for this hour, or the next daylight hour. Attributes: inputs, reasons, and a 7-day `forecast`. |
| `sensor.<spot>_<surf\|mtb\|snorkel\|ski>_next_good_window` | e.g. `Sat 11–14 · 82` in the spot's local time, or `None in 7 days`. |
| `sensor.conditions_best_next` | The best upcoming window across all spots. |

If a forecast can't be fetched, that spot's sensors go *unavailable* instead of
showing old scores.

## Known limits

- **Swell is an offshore estimate.** The wave model's grid is about 25 km, so
  it's not a reading for the break itself.
- **Trip spots found automatically are rough.** Their offshore direction is
  guessed from the coastline. You can pin real spots with **Add a spot**.
- **Tides aren't used.**

## Adding an activity

1. Write a scoring module in `custom_components/conditions_watcher/scoring/`.
   It needs `score_hours()` and `describe()`, as in `surf.py`, `mtb.py`,
   `snorkel.py` and `ski.py`.
2. Register it in `scoring/__init__.py`.

Sensors, windows, pings, trips and the dashboard pick it up automatically.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest
```
