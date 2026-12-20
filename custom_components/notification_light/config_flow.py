"""Choosing the light, when it is quiet and its defaults."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.components.light import ATTR_EFFECT_LIST
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    ColorRGBSelector,
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
)

from .const import CONF_ACTIVE_ENTITY, CONF_EFFECT, CONF_LIGHT, CONF_QUIET_ENTITY, CONF_RGB_COLOR, DOMAIN, WHITE
from .controller import has_effect


def _schema(hass: HomeAssistant, values: Mapping[str, Any]) -> vol.Schema:
    light = hass.states.get(values.get(CONF_LIGHT, ""))
    # The effects can be listed only once the light has been chosen.
    effects = (light.attributes.get(ATTR_EFFECT_LIST) or []) if light else []
    # The optional ones get a suggested value rather than a default, so that the field can be emptied.
    return vol.Schema(
        {
            vol.Required(CONF_LIGHT, default=values.get(CONF_LIGHT, vol.UNDEFINED)): EntitySelector(EntitySelectorConfig(domain="light")),
            vol.Optional(CONF_QUIET_ENTITY, description={"suggested_value": values.get(CONF_QUIET_ENTITY)}): EntitySelector(
                EntitySelectorConfig(domain=["schedule", "input_boolean", "binary_sensor"])
            ),
            vol.Optional(CONF_ACTIVE_ENTITY, description={"suggested_value": values.get(CONF_ACTIVE_ENTITY)}): EntitySelector(
                EntitySelectorConfig(domain=["schedule", "input_boolean", "binary_sensor"])
            ),
            vol.Required(CONF_RGB_COLOR, default=list(values.get(CONF_RGB_COLOR, WHITE))): ColorRGBSelector(),
            vol.Optional(CONF_EFFECT, description={"suggested_value": values.get(CONF_EFFECT)}): (
                SelectSelector(SelectSelectorConfig(options=effects, custom_value=True)) if effects else TextSelector()
            ),
        }
    )


def _errors(hass: HomeAssistant, values: Mapping[str, Any]) -> dict[str, str]:
    effect = values.get(CONF_EFFECT)
    return {CONF_EFFECT: "unknown_effect"} if effect and not has_effect(hass, values[CONF_LIGHT], effect) else {}


class NotificationLightConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds a light."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> NotificationLightOptionsFlow:
        """Return the flow of the settings."""
        return NotificationLightOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the light."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match({CONF_LIGHT: user_input[CONF_LIGHT]})
            errors = _errors(self.hass, user_input)
            if not errors:
                state = self.hass.states.get(user_input[CONF_LIGHT])
                return self.async_create_entry(title=state.name if state else user_input[CONF_LIGHT], data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(self.hass, user_input or {}), errors=errors)


class NotificationLightOptionsFlow(OptionsFlow):
    """Changes the light, when it is quiet or its defaults."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the same things again."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _errors(self.hass, user_input)
            others = (entry for entry in self.hass.config_entries.async_entries(DOMAIN) if entry is not self.config_entry)
            if any(entry.options[CONF_LIGHT] == user_input[CONF_LIGHT] for entry in others):
                errors[CONF_LIGHT] = "already_configured"
            if not errors:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(self.hass, user_input or self.config_entry.options), errors=errors)
