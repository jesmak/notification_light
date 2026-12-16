"""Notification light: shares one light between everything that signals with it."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import services
from .const import DOMAIN
from .controller import Controller, NotificationLightConfigEntry

PLATFORMS = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the actions."""
    services.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NotificationLightConfigEntry) -> bool:
    """Set up a light."""
    entry.runtime_data = Controller(hass, entry)
    await entry.runtime_data.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NotificationLightConfigEntry) -> bool:
    """Unload a light."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: NotificationLightConfigEntry) -> None:
    """Remove a light's stored events."""
    await Controller(hass, entry).async_remove()


async def _async_updated(hass: HomeAssistant, entry: NotificationLightConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
