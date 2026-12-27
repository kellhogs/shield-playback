"""Gemeinsame Basis der Zusatz-Entitäten."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import ShieldConfigEntry
from .const import DOMAIN


class ShieldEntity(Entity):
    """Gehört zum Gerät der Shield und hört auf den Monitor."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ShieldConfigEntry, key: str) -> None:
        self._monitor = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})

    async def async_added_to_hass(self) -> None:
        """Auf Änderungen hören."""
        self.async_on_remove(self._monitor.add_listener(self._changed))

    @callback
    def _changed(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Verfügbar, solange ADB antwortet."""
        return self._monitor.available
