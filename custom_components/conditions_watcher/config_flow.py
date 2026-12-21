"""Config flow (filled in by the settings task)."""
from homeassistant.config_entries import ConfigFlow

from .const import DOMAIN


class ConditionsWatcherConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1
