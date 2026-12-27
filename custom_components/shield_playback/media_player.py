"""Media-Player-Entität."""

from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ShieldConfigEntry
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ShieldConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Entität anlegen."""
    async_add_entities([ShieldPlaybackPlayer(entry)])


class ShieldPlaybackPlayer(MediaPlayerEntity):
    """Zeigt an, was auf der Shield läuft. Steuert nichts."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_supported_features = MediaPlayerEntityFeature(0)
    _unrecorded_attributes = frozenset({"sessions"})

    def __init__(self, entry: ShieldConfigEntry) -> None:
        self._monitor = entry.runtime_data
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="NVIDIA",
            model="Shield",
        )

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

    @property
    def state(self) -> MediaPlayerState:
        """Wiedergabestatus."""
        return MediaPlayerState(self._monitor.playback.state)

    @property
    def app_id(self) -> str | None:
        """Paketname der App, die abspielt (nicht die im Vordergrund)."""
        return self._monitor.playback.package

    @property
    def media_title(self) -> str | None:
        """Titel, falls die App einen meldet."""
        return self._monitor.playback.title

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Zusatzinfos für Automationen und Fehlersuche."""
        return {
            "foreground_app": self._monitor.foreground,
            "sessions": [f"{s.package}: {s.state}" for s in self._monitor.sessions],
        }
