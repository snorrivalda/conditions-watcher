"""Constants for Conditions Watcher."""

DOMAIN = "conditions_watcher"

UPDATE_INTERVAL_MIN = 60
CELL_DEG = 0.05
TRIP_SURF_RADIUS_KM = 30
ALERT_LOOKAHEAD_H = 72
ALERT_IMPROVE_BY = 10
DEFAULT_PLAN_TIME = "19:00:00"
TRIP_WATCH_DAYS_BEFORE = 7
CALENDAR_LOOKAHEAD_DAYS = 30

HOME_SPOTS_ICELAND = [
    {"id": "thorlakshofn", "name": "Þorlákshöfn", "lat": 63.85, "lon": -21.38,
     "activities": ["surf"], "offshore_from_deg": 0, "drying": "fast"},
    {"id": "grindavik", "name": "Grindavík", "lat": 63.84, "lon": -22.43,
     "activities": ["surf", "snorkel"], "offshore_from_deg": 0, "drying": "fast",
     "water": "cold"},
    {"id": "sandvik", "name": "Sandvík", "lat": 63.85, "lon": -22.71,
     "activities": ["surf"], "offshore_from_deg": 90, "drying": "fast"},
    {"id": "straumsvik", "name": "Straumsvík", "lat": 64.045, "lon": -22.045,
     "activities": ["snorkel"], "water": "cold", "sheltered": True},
    {"id": "hvalfjordur", "name": "Hvalfjörður", "lat": 64.37, "lon": -21.55,
     "activities": ["snorkel"], "water": "cold", "sheltered": True},
    {"id": "blafjoll", "name": "Bláfjöll", "lat": 63.983, "lon": -21.656,
     "activities": ["ski"]},
    {"id": "skalafell", "name": "Skálafell", "lat": 64.244, "lon": -21.454,
     "activities": ["ski"]},
    {"id": "heidmork", "name": "Heiðmörk", "lat": 64.07, "lon": -21.80,
     "activities": ["mtb"], "drying": "fast"},
    {"id": "esja", "name": "Esja", "lat": 64.24, "lon": -21.69,
     "activities": ["mtb"], "drying": "normal"},
    {"id": "ulfarsfell", "name": "Úlfarsfell", "lat": 64.13, "lon": -21.68,
     "activities": ["mtb"], "drying": "normal"},
    {"id": "hengill", "name": "Hengill", "lat": 64.03, "lon": -21.22,
     "activities": ["mtb"], "drying": "fast"},
]

# Built-in spots the first release seeded. An install from before seeded_ids was
# recorded was offered exactly these, so any of them missing was removed on purpose.
FIRST_SEED_IDS = ("thorlakshofn", "grindavik", "sandvik", "straumsvik", "hvalfjordur")
