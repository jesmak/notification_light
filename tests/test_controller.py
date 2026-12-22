"""What the light is told, with a made-up ring that has effects of its own."""

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.notification_light.const import DOMAIN
from custom_components.notification_light.controller import GAP

LIGHT = "light.ring"
SENSOR = "sensor.ring_showing"
GREEN, RED, WHITE = [0, 255, 0], [255, 0, 0], [255, 255, 255]


@pytest.fixture(autouse=True)
def waits() -> Iterator[list[float]]:
    """Write down the waits instead of waiting, as the frozen clock would never end them."""
    waits: list[float] = []
    sleep = asyncio.sleep

    async def wait(seconds: float) -> None:
        if seconds:
            waits.append(seconds)
        await sleep(0)

    with patch("asyncio.sleep", wait):
        yield waits


class Ring:
    """Plays the ring and writes down what it is told."""

    def __init__(self, hass: HomeAssistant, freezer: Any) -> None:
        self.hass, self.freezer = hass, freezer
        self.told: list[Any] = []
        self.brightness: int | None = None
        self.broken = False
        self.blinks_away = False
        self.available(True)
        hass.states.async_set("schedule.night", "off")
        self.entry = MockConfigEntry(domain=DOMAIN, title="Ring", options={"light": LIGHT, "quiet_entity": "schedule.night"})
        self.entry.add_to_hass(hass)

    @callback
    def _called(self, call: ServiceCall) -> None:
        if self.broken:
            raise HomeAssistantError("no answer")
        if self.blinks_away:
            self.blinks_away = False
            self.available(False)
            self.available(True)
        data = call.data
        self.brightness = data.get("brightness_pct")
        self.told.append("off" if call.service == "turn_off" else (list(data.get("rgb_color", [])), data.get("effect")))

    def available(self, available: bool) -> None:
        attributes = {"effect_list": ["None", "Pulse"]} if available else {}
        self.hass.states.async_set(LIGHT, "off" if available else "unavailable", attributes)

    async def set_up(self) -> None:
        # The light component registers its own actions, so the made-up ones come after it.
        assert await async_setup_component(self.hass, "light", {})
        for service in ("turn_on", "turn_off"):
            self.hass.services.async_register("light", service, self._called)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()

    async def act(self, action: str, **data: Any) -> None:
        await self.hass.services.async_call(DOMAIN, action, {"entity_id": SENSOR, **data}, blocking=True)
        await self.hass.async_block_till_done()

    async def wait(self, seconds: float) -> None:
        self.freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(self.hass, dt_util.utcnow())
        await self.hass.async_block_till_done()

    def new(self) -> list[Any]:
        """Return what the ring has been told since the last time."""
        told, self.told = self.told, []
        return told


@pytest.fixture
async def ring(hass: HomeAssistant, freezer: Any) -> Ring:
    ring = Ring(hass, freezer)
    await ring.set_up()
    assert ring.new() == ["off"]
    return ring


async def test_a_one_off_interrupts_an_ongoing_event_and_gives_the_light_back(hass: HomeAssistant, ring: Ring) -> None:
    await ring.act("start", event_id="mail", rgb_color=GREEN, effect="Pulse")
    await ring.act("play", event_id="goal", rgb_color=RED, duration=3)
    assert hass.states.get(SENSOR).state == "goal"
    # The effect of the event before has to be ended by name.
    assert ring.new() == [(GREEN, "Pulse"), (RED, "None")]
    await ring.wait(4)
    assert ring.new() == [(GREEN, "Pulse")]
    assert hass.states.get(SENSOR).state == "mail"
    await ring.act("cancel", event_id="mail")
    assert ring.new() == ["off"]
    assert hass.states.get(SENSOR).state == "idle"


async def test_one_offs_that_look_the_same_are_told_apart(ring: Ring, waits: list[float]) -> None:
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    await ring.act("play", rgb_color=GREEN)
    assert ring.new() == [(GREEN, "None"), "off", (GREEN, "None")]
    assert waits == [GAP]
    # The ongoing event looks the same too, but it only goes on.
    await ring.wait(4)
    assert ring.new() == []


async def test_the_gap_is_not_taken_from_the_time_of_the_one_off_after_it(hass: HomeAssistant, ring: Ring) -> None:
    await ring.act("play", event_id="first", rgb_color=GREEN, duration=3)
    await ring.act("play", event_id="second", rgb_color=GREEN, duration=3)
    await ring.wait(3)
    assert hass.states.get(SENSOR).state == "second"
    # Timers fire up to half a second early here, so this is 3.4 seconds.
    await ring.wait(2.9)
    assert hass.states.get(SENSOR).state == "second"
    await ring.wait(0.2)
    assert hass.states.get(SENSOR).state == "idle"


@pytest.mark.parametrize(
    ("effects", "none"), [(["Solid", "Blink"], "Solid"), (["Solid", "Blink", "None"], "None"), (["Blink", "off"], "off")]
)
async def test_an_effect_is_ended_by_the_lights_own_name_for_none(hass: HomeAssistant, ring: Ring, effects: list[str], none: str) -> None:
    hass.states.async_set(LIGHT, "off", {"effect_list": effects})
    await ring.act("start", event_id="leak", rgb_color=RED, effect="Blink")
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    assert ring.new() == [(RED, "Blink"), (GREEN, none)]


async def test_the_defaults_are_used_for_what_an_event_does_not_say(hass: HomeAssistant, ring: Ring) -> None:
    await ring.act("start", event_id="mail")
    assert ring.new() == [(WHITE, "None")]
    hass.config_entries.async_update_entry(ring.entry, options={"light": LIGHT, "rgb_color": RED, "effect": "Pulse"})
    await hass.async_block_till_done()
    assert ring.new() == [(RED, "Pulse")]
    await ring.act("play", rgb_color=GREEN, effect="None")
    assert ring.new() == [(GREEN, "None")]


async def test_the_light_catches_up_when_it_comes_back(hass: HomeAssistant, ring: Ring) -> None:
    ring.available(False)
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    assert ring.new() == []
    ring.available(True)
    await hass.async_block_till_done()
    assert ring.new() == [(GREEN, "None")]


async def test_a_light_that_was_away_during_a_command_is_told_again(ring: Ring) -> None:
    ring.blinks_away = True
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    assert ring.new() == [(GREEN, "None"), (GREEN, "None")]


async def test_a_command_that_failed_is_sent_again_at_the_next_change(ring: Ring) -> None:
    ring.broken = True
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    ring.broken = False
    await ring.act("start", event_id="laundry", rgb_color=GREEN, priority="low")
    assert ring.new() == [(GREEN, "None")]


async def test_ongoing_events_survive_a_reload_and_one_offs_do_not(hass: HomeAssistant, ring: Ring) -> None:
    await ring.act("start", event_id="mail", rgb_color=GREEN, effect="Pulse", brightness_pct=30, priority="high")
    await ring.act("play", event_id="goal", rgb_color=RED)
    ring.new()
    assert await hass.config_entries.async_reload(ring.entry.entry_id)
    await hass.async_block_till_done()
    assert ring.new() == [(GREEN, "Pulse")]
    assert ring.brightness == 30
    assert hass.states.get(SENSOR).attributes["priority"] == "high"


async def test_quiet_hours_follow_the_schedule(hass: HomeAssistant, ring: Ring) -> None:
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    hass.states.async_set("schedule.night", "on")
    await hass.async_block_till_done()
    await ring.act("play", rgb_color=RED)
    await ring.act("play", rgb_color=RED, priority="critical")
    await ring.wait(4)
    hass.states.async_set("schedule.night", "off")
    await hass.async_block_till_done()
    assert ring.new() == [(GREEN, "None"), "off", (RED, "None"), "off", (GREEN, "None")]


async def test_it_is_quiet_until_the_schedule_says_otherwise(hass: HomeAssistant, freezer: Any) -> None:
    ring = Ring(hass, freezer)
    hass.states.async_remove("schedule.night")
    await ring.set_up()
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    assert ring.new() == ["off"]
    for state, told in (("off", [(GREEN, "None")]), ("unavailable", []), ("on", ["off"]), ("unavailable", [])):
        hass.states.async_set("schedule.night", state)
        await hass.async_block_till_done()
        assert ring.new() == told


async def test_it_shows_only_while_the_display_is_on_and_it_is_not_quiet_hours(hass: HomeAssistant, freezer: Any) -> None:
    ring = Ring(hass, freezer)
    hass.config_entries.async_update_entry(ring.entry, options={**ring.entry.options, "active_entity": "binary_sensor.display"})
    await ring.set_up()
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    assert ring.new() == ["off"]
    for entity, state, told in (
        ("binary_sensor.display", "on", [(GREEN, "None")]),
        ("binary_sensor.display", "unavailable", []),
        ("binary_sensor.display", "off", ["off"]),
        ("schedule.night", "on", []),
        ("binary_sensor.display", "on", []),
        ("schedule.night", "off", [(GREEN, "None")]),
    ):
        hass.states.async_set(entity, state)
        await hass.async_block_till_done()
        assert ring.new() == told


async def test_renamed_entities_are_followed(hass: HomeAssistant, freezer: Any) -> None:
    registry = er.async_get(hass)
    registry.async_get_or_create("light", "test", "ring", suggested_object_id="ring")
    registry.async_get_or_create("schedule", "test", "night", suggested_object_id="night")
    ring = Ring(hass, freezer)
    await ring.set_up()
    await ring.act("start", event_id="mail", rgb_color=GREEN)
    ring.new()

    registry.async_update_entity("light.ring", name="Ring of the desk")
    await hass.async_block_till_done()
    assert ring.new() == []

    registry.async_update_entity("light.ring", new_entity_id="light.desk")
    registry.async_update_entity("schedule.night", new_entity_id="schedule.sleep")
    hass.states.async_set("light.desk", "off", {"effect_list": ["None"]})
    hass.states.async_set("schedule.sleep", "off")
    await hass.async_block_till_done()
    assert ring.entry.options == {"light": "light.desk", "quiet_entity": "schedule.sleep"}
    assert ring.new()[-1] == (GREEN, "None")

    hass.states.async_set("schedule.sleep", "on")
    await hass.async_block_till_done()
    assert ring.new() == ["off"]


async def test_an_effect_the_light_does_not_have_is_refused(ring: Ring) -> None:
    with pytest.raises(ServiceValidationError):
        await ring.act("play", effect="Puls")


async def test_the_settings_refuse_a_light_in_use_and_an_effect_the_light_does_not_have(hass: HomeAssistant, ring: Ring) -> None:
    MockConfigEntry(domain=DOMAIN, options={"light": "light.lamp"}).add_to_hass(hass)
    flow = await hass.config_entries.options.async_init(ring.entry.entry_id)
    for light, effect, errors in (
        ("light.lamp", "Pulse", {"light": "already_configured"}),
        (LIGHT, "Puls", {"effect": "unknown_effect"}),
        (LIGHT, "Pulse", None),
    ):
        result = await hass.config_entries.options.async_configure(flow["flow_id"], {"light": light, "effect": effect})
        assert result.get("errors") == errors
    await hass.async_block_till_done()
    assert ring.entry.options == {"light": LIGHT, "rgb_color": WHITE, "effect": "Pulse"}
