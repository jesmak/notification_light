"""What the light shows, and the target of the actions."""

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import ulid

from .const import DOMAIN
from .controller import Controller, NotificationLightConfigEntry
from .events import Event, Look, Priority

IDLE = "idle"


async def async_setup_entry(
    hass: HomeAssistant, entry: NotificationLightConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the light's sensor."""
    async_add_entities([ShowingSensor(entry.runtime_data)])


def _summary(event: Event) -> dict[str, Any]:
    return {"event_id": event.event_id, "priority": event.priority.name.lower()}


class ShowingSensor(SensorEntity):
    """The ID of the event the light shows."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "showing"
    _unrecorded_attributes = frozenset({"ongoing", "queue"})

    def __init__(self, controller: Controller) -> None:
        """Belong to the light's entry."""
        entry = controller.entry
        self._controller = controller
        self._attr_unique_id = f"{entry.entry_id}_showing"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=entry.title, entry_type=DeviceEntryType.SERVICE)

    async def async_added_to_hass(self) -> None:
        """Follow the events."""
        self.async_on_remove(self._controller.add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> str:
        """Return the ID of the event that shows."""
        event = self._controller.events.showing
        return event.event_id if event else IDLE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return how important the event is, and what else there is."""
        events = self._controller.events
        showing = events.showing
        return {
            "priority": showing.priority.name.lower() if showing else None,
            "ongoing": [_summary(event) for event in events.ongoing.values()],
            "queue": [_summary(event) for event in sorted(events.waiting, key=lambda event: -event.priority)],
            "quiet": events.quiet,
        }

    async def async_start_event(self, event_id: str, **look: Any) -> None:
        """Start or update an ongoing event."""
        self._controller.start(self._event(event_id, None, **look))

    async def async_play_event(self, duration: float, event_id: str | None = None, **look: Any) -> None:
        """Play a one-off. One without an ID gets its own, so it never takes another's place."""
        self._controller.play(self._event(event_id or ulid.ulid_now(), duration, **look))

    async def async_cancel_event(self, event_id: str) -> None:
        """Cancel the events with the ID."""
        self._controller.cancel(event_id)

    async def async_clear_event(self) -> None:
        """Cancel everything."""
        self._controller.clear()

    def _event(
        self,
        event_id: str,
        duration: float | None,
        priority: str,
        brightness_pct: int,
        rgb_color: tuple[int, int, int] | None = None,
        effect: str | None = None,
    ) -> Event:
        if effect and not self._controller.knows_effect(effect):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_effect", translation_placeholders={"effect": effect}
            )
        return Event(event_id, Priority[priority.upper()], Look(rgb_color, brightness_pct, effect), duration)
