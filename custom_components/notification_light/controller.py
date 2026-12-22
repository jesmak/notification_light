"""Keeps a light showing what its events say."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS_PCT,
    ATTR_EFFECT,
    ATTR_EFFECT_LIST,
    ATTR_RGB_COLOR,
    ATTR_TRANSITION,
)
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, SERVICE_TURN_ON, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import CALLBACK_TYPE, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.core import Event as HassEvent
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_registry import EventEntityRegistryUpdatedData
from homeassistant.helpers.event import async_call_later, async_track_entity_registry_updated_event, async_track_state_change_event
from homeassistant.helpers.storage import Store

from .const import CONF_ACTIVE_ENTITY, CONF_EFFECT, CONF_LIGHT, CONF_QUIET_ENTITY, CONF_RGB_COLOR, DOMAIN, WHITE
from .events import Event, Events, Look, Priority

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY = 1
# How long the light is off before a one-off that looks the same as what it showed, so the two can be told apart.
GAP = 0.5
# What integrations call having no effect, the most certain first. Solid is WLED's.
NO_EFFECT = ("none", "off", "solid")

type NotificationLightConfigEntry = ConfigEntry[Controller]


def _available(state: State | None) -> bool:
    return state is not None and state.state != STATE_UNAVAILABLE


def has_effect(hass: HomeAssistant, light: str, effect: str) -> bool:
    """Return whether the light has the effect. An unavailable light can't tell, so it gets the benefit of the doubt."""
    state = hass.states.get(light)
    return not _available(state) or effect in (state.attributes.get(ATTR_EFFECT_LIST) or [])


class Controller:
    """A light, its events and what keeps it quiet."""

    def __init__(self, hass: HomeAssistant, entry: NotificationLightConfigEntry) -> None:
        """Take the settings."""
        self.hass = hass
        self.entry = entry
        self.events = Events()
        self._light: str = entry.options[CONF_LIGHT]
        # The entities that can keep the light quiet, each with the state in which it doesn't.
        entities = {entry.options.get(CONF_QUIET_ENTITY): STATE_OFF, entry.options.get(CONF_ACTIVE_ENTITY): STATE_ON}
        self._showing_states: dict[str, str] = {entity: state for entity, state in entities.items() if entity}
        self._quieted_by: set[str] = set()
        self._default_color: tuple[int, int, int] = tuple(entry.options.get(CONF_RGB_COLOR, WHITE))
        self._default_effect: str | None = entry.options.get(CONF_EFFECT)
        self._store: Store[list[dict[str, Any]]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._listeners: list[CALLBACK_TYPE] = []
        self._timed: Event | None = None
        self._cancel_timer: CALLBACK_TYPE | None = None
        self._lock = asyncio.Lock()
        # What the light was last told to show. Not known at first, nor after a command that failed.
        self._sent: Event | None = None
        self._sent_known = False

    async def async_start(self) -> None:
        """Bring the stored events back and follow the light and what keeps it quiet."""
        for stored in await self._store.async_load() or []:
            color = stored["rgb_color"]
            look = Look(tuple(color) if color else None, stored["brightness_pct"], stored["effect"])
            self.events.start(Event(stored["event_id"], Priority(stored["priority"]), look))
        self.entry.async_on_unload(async_track_state_change_event(self.hass, self._light, self._light_changed))
        if self._showing_states:
            # Quiet until every entity says otherwise, as at a restart they may come after this.
            self._quieted_by = {entity for entity, state in self._showing_states.items() if not self.hass.states.is_state(entity, state)}
            self.events.set_quiet(bool(self._quieted_by))
            self.entry.async_on_unload(async_track_state_change_event(self.hass, list(self._showing_states), self._quiet_changed))
        followed = [self._light, *self._showing_states]
        self.entry.async_on_unload(async_track_entity_registry_updated_event(self.hass, followed, self._registry_changed))
        self.entry.async_on_unload(self._stop_timer)
        self._updated()

    async def async_stop(self) -> None:
        """Store the events at once, as a reload reads them before a delayed save would be written."""
        await self._store.async_save(self._to_store())

    async def async_remove(self) -> None:
        """Remove the stored events."""
        await self._store.async_remove()

    @callback
    def add_listener(self, listener: CALLBACK_TYPE) -> Callable[[], None]:
        """Call the listener whenever the events change."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def knows_effect(self, effect: str) -> bool:
        """Return whether the light has the effect."""
        return has_effect(self.hass, self._light, effect)

    @callback
    def start(self, event: Event) -> None:
        """Start or update an ongoing event."""
        self.events.start(event)
        self._ongoing_changed()

    @callback
    def play(self, event: Event) -> None:
        """Play a one-off."""
        self.events.play(event)
        self._updated()

    @callback
    def cancel(self, event_id: str) -> None:
        """Cancel the events with the ID."""
        self.events.cancel(event_id)
        self._ongoing_changed()

    @callback
    def clear(self) -> None:
        """Cancel everything."""
        self.events.clear()
        self._ongoing_changed()

    @callback
    def _ongoing_changed(self) -> None:
        self._store.async_delay_save(self._to_store, SAVE_DELAY)
        self._updated()

    def _to_store(self) -> list[dict[str, Any]]:
        return [
            {
                "event_id": event.event_id,
                "priority": int(event.priority),
                "rgb_color": event.look.rgb_color,
                "brightness_pct": event.look.brightness_pct,
                "effect": event.look.effect,
            }
            for event in self.events.ongoing.values()
        ]

    @callback
    def _light_changed(self, event: HassEvent[EventStateChangedData]) -> None:
        # A light that comes back may show anything, whatever it was told before or while it was away.
        if _available(event.data["new_state"]) and not _available(event.data["old_state"]):
            self._send_later(again=True)

    @callback
    def _registry_changed(self, event: HassEvent[EventEntityRegistryUpdatedData]) -> None:
        """Follow an entity whose ID changes. The changed settings reload the entry."""
        old = event.data.get("old_entity_id")
        if old is None:
            return
        entities = {
            key: event.data["entity_id"]
            for key in (CONF_LIGHT, CONF_QUIET_ENTITY, CONF_ACTIVE_ENTITY)
            if self.entry.options.get(key) == old
        }
        self.hass.config_entries.async_update_entry(self.entry, options={**self.entry.options, **entities})

    @callback
    def _quiet_changed(self, event: HassEvent[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        # An entity that is away changes nothing.
        if state and state.state in (STATE_ON, STATE_OFF):
            if state.state == self._showing_states[state.entity_id]:
                self._quieted_by.discard(state.entity_id)
            else:
                self._quieted_by.add(state.entity_id)
            self.events.set_quiet(bool(self._quieted_by))
            self._updated()

    @callback
    def _updated(self) -> None:
        """Time the one-off that plays, tell the listeners, and bring the light up to date."""
        playing = self.events.playing
        if playing is not self._timed:
            self._stop_timer()
            self._timed = playing
            if playing and playing.duration:
                # The gap before it isn't taken from its time.
                gap = GAP if self._looks_like_sent(playing) else 0
                self._cancel_timer = async_call_later(self.hass, playing.duration + gap, self._played)
        for listener in self._listeners:
            listener()
        self._send_later()

    @callback
    def _played(self, _now: Any) -> None:
        self._cancel_timer = None
        self.events.advance()
        self._updated()

    @callback
    def _stop_timer(self) -> None:
        if self._cancel_timer:
            self._cancel_timer()
            self._cancel_timer = None

    @callback
    def _send_later(self, again: bool = False) -> None:
        self.entry.async_create_task(self.hass, self._send(again))

    async def _send(self, again: bool) -> None:
        """Make the light show what it should, one command at a time. Again tells it even what it was told last."""
        async with self._lock:
            state = self.hass.states.get(self._light)
            if not _available(state):
                self._sent_known = False
                return
            event = self.events.showing
            if self._sent_known and not again:
                if event is self._sent:
                    return
                if event and self._looks_like_sent(event):
                    if event.duration is None:
                        self._sent = event
                        return
                    await self._call(SERVICE_TURN_OFF, {ATTR_TRANSITION: 0})
                    await asyncio.sleep(GAP)
                    event = self.events.showing
            if event is None:
                sent = await self._call(SERVICE_TURN_OFF, {})
            else:
                sent = await self._call(SERVICE_TURN_ON, self._turn_on_data(self._look(event), state))
            self._sent, self._sent_known = event, sent

    def _looks_like_sent(self, event: Event) -> bool:
        return self._sent_known and self._sent is not None and self._look(event) == self._look(self._sent)

    def _look(self, event: Event) -> Look:
        """Return what to show for the event, with the defaults for what it doesn't say."""
        look = event.look
        return replace(look, rgb_color=look.rgb_color or self._default_color, effect=look.effect or self._default_effect)

    def _turn_on_data(self, look: Look, state: State) -> dict[str, Any]:
        data: dict[str, Any] = {ATTR_BRIGHTNESS_PCT: look.brightness_pct, ATTR_RGB_COLOR: look.rgb_color}
        # Without its "no effect" a light would go on with the effect of the event before. Integrations spell it differently.
        names = {name.lower(): name for name in state.attributes.get(ATTR_EFFECT_LIST) or []}
        none = next((names[name] for name in NO_EFFECT if name in names), None)
        if effect := look.effect or none:
            data[ATTR_EFFECT] = effect
        return data

    async def _call(self, service: str, data: dict[str, Any]) -> bool:
        try:
            await self.hass.services.async_call(LIGHT_DOMAIN, service, {ATTR_ENTITY_ID: self._light, **data}, blocking=True)
        except HomeAssistantError as err:
            _LOGGER.warning("%s didn't take a command: %s", self._light, err)
            return False
        return True
