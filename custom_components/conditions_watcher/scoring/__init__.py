"""Activity registry. Add a new activity by registering it here."""
from .base import Activity
from .surf import SurfActivity

ACTIVITIES: dict[str, Activity] = {
    "surf": SurfActivity(),
}
