# Resort skiing — design (short)

Date: 2026-12-24
Status: approved by the user ("Bláfjöll and Skálafell, resort skiing, go")

## Intent
Get a ping on good resort-skiing days at Bláfjöll and Skálafell, and on ski trips.
In Iceland a good day mostly comes down to wind, since the lifts stop in strong
wind, and to light (flat light under low cloud).

## Approaches
1. **Chosen: a new `ski` activity on the same machinery as the others.** It
   scores wind, light, snow cover, temperature and rain, with a bonus for a
   powder day.
2. Scraping resort open/closed status. Rejected: it's fragile and differs per
   resort. Instead, the alert says to check the resort is open.
3. Scoring avalanche danger. Rejected: that's out of scope for resort skiing and
   can't be forecast here.

## Rules (all user-editable)
**Ruled out:**
- Dark hours.
- Any missing input (no data).
- Rain over 0.2 mm/h.
- Snow depth under 20 cm.
- Wind over 40 km/h ("lifts likely closed").
- Warmer than +3 °C ("slushy").

**What lowers the score (each factor multiplies the score):**
- **Wind:** full score at 25 km/h or less, falling to 0.5 at 40 km/h. Gusts over
  40 km/h ×0.7.
- **Light (low cloud):** full score at 40% or less, falling to 0.8 at 70%.
  Over 70% scores 0.6 ("flat light").
- **Cold:** below −15 °C ×0.7.
- **Snowing:** 1 cm/h or more ×0.8.
- **Fresh snow:** a day without 5 cm or more of fresh snow in the last 48 h
  ×0.85. So a clear calm day scores 85, and a powder day scores 100.

The alert summary ends with "check the resort is open".

## Spots and trips
- **Home spots:**
  - **Bláfjöll:** 63.983, -21.656.
  - **Skálafell:** 64.244, -21.454.
- **Trips:** the title keywords `ski`, `skiing` or `snowboard` add a ski spot at
  the stay location.

## Builder's calls
- Activity key `ski`, label "ski", emoji ⛷️.
- New forecast inputs: `snowfall` (cm), `snow_depth` (m), `cloud_cover_low` (%)
  and `rain` (mm).
- Open-Meteo already adjusts temperature to the terrain height, so no extra
  elevation handling is needed.
