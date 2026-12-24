# Snorkel & free diving — design (short)

Date: 2026-12-24
Status: approved by the user ("Go")

## Intent
The family snorkels and free dives. Abroad, a good day is warm, with little wind
or waves, and preferably sunny. At home (Grindavík, Straumsvík, Hvalfjörður), they
only go when conditions are perfect.

## Approaches
1. **Chosen: one new `snorkel` activity, with a per-spot water type, cold or warm.**
   It reuses all the existing plumbing: sensors, windows, pings, trips, the
   dashboard and the plan.
2. Two separate activities, snorkel and freedive. Rejected: their conditions are
   the same, so this would double the sensors and settings.
3. A higher ping threshold for home spots only. Rejected: it keeps warm-weather
   rules that can never be met in Iceland (22 °C air).

## Rules (all user-editable)
**Every hour:** daylight, and not raining (0.2 mm/h or less).

**Warm water** (the default, used for trips):
- Total wave height up to 0.5 m.
- Wind up to 15 km/h and gusts up to 25 km/h.
- Air temperature at least 22 °C.
- Sun is preferred: overcast lowers the score but does not rule the hour out.

**Cold water** (home spots, drysuit days, perfect only):
- Waves up to 0.3 m.
- Wind: full score at 8 km/h or less, and the hour is ruled out above 12 km/h.
- Cloud: full score at 30% or less, and the hour is ruled out above 60%.
- Rain: less than 5 mm in the last 48 h, because runoff clouds the water.
- Air temperature at least 5 °C.
- Being slightly off on more than one of these drops the score below 70.

**Sheltered spots** (fjords) ignore the wave forecast, since its 25 km grid
doesn't reach inside, and use wind as the measure of calm water.

**Sea temperature** is shown, but not scored.

## Spots
These are added to the Iceland preset:
- **Grindavík:** snorkel is added next to surf. Cold water.
- **Straumsvík:** at about 64.045, -22.045. Snorkel only, cold water.
- **Hvalfjörður:** at about 64.37, -21.55. Snorkel only, cold water, sheltered.

## Trips
- Title keywords `snorkel`, `dive`, `diving`, `freedive` or `freediving` mean the
  trip includes snorkelling.
- Snorkel spots are OpenStreetMap snorkel or scuba sites within 30 km, falling
  back to beaches. They use warm-water rules.

## Builder's calls
- Activity key `snorkel`, label "snorkel", emoji 🤿.
- The forecast now also includes total wave height, cloud cover and sea surface
  temperature.
