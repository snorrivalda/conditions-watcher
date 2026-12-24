"""Activity registry. Add a new activity by registering it here."""
from .base import Activity
from .mtb import MtbActivity
from .ski import SkiActivity
from .snorkel import SnorkelActivity
from .surf import SurfActivity

ACTIVITIES: dict[str, Activity] = {
    "surf": SurfActivity(),
    "mtb": MtbActivity(),
    "snorkel": SnorkelActivity(),
    "ski": SkiActivity(),
}
