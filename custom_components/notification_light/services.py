"""The actions that say what has happened."""

from typing import Any

import voluptuous as vol
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_platform_entity_service

from .const import DOMAIN
from .events import Priority

EVENT_ID = vol.All(cv.string, vol.Length(min=1, max=100))
LOOK: dict[Any, Any] = {
    vol.Optional("rgb_color"): vol.All(vol.Coerce(tuple), vol.ExactSequence((cv.byte,) * 3)),
    vol.Optional("brightness_pct", default=100): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
    vol.Optional("effect"): cv.string,
    vol.Optional("priority", default="normal"): vol.In([priority.name.lower() for priority in Priority]),
}

ACTIONS: dict[str, dict[Any, Any]] = {
    "start": {vol.Required("event_id"): EVENT_ID, **LOOK},
    "play": {
        vol.Optional("event_id"): EVENT_ID,
        **LOOK,
        vol.Optional("duration", default=3): vol.All(vol.Coerce(float), vol.Range(min=1, max=3600)),
    },
    "cancel": {vol.Required("event_id"): EVENT_ID},
    "clear": {},
}


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the actions, each a method of the light's sensor."""
    for name, schema in ACTIONS.items():
        async_register_platform_entity_service(hass, DOMAIN, name, entity_domain=Platform.SENSOR, schema=schema, func=f"async_{name}_event")
