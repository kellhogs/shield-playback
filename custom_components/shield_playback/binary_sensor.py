"""Bildschirmschoner als Binärsensor."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ShieldConfigEntry
from .entity import ShieldEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ShieldConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensor anlegen."""
    async_add_entities([ScreensaverSensor(entry, "screensaver")])


class ScreensaverSensor(ShieldEntity, BinarySensorEntity):
    """An, solange der Bildschirmschoner läuft."""

    _attr_translation_key = "screensaver"
    _attr_icon = "mdi:sleep"

    @property
    def is_on(self) -> bool:
        """Läuft er gerade?"""
        return self._monitor.dreaming
