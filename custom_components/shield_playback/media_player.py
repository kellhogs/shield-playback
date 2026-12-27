"""Media-Player-Entität."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.media_player import (
    DOMAIN as MEDIA_PLAYER_DOMAIN,
)
from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    EventStateChangedData,
    TrackStates,
    async_track_state_change_filtered,
)

from . import ShieldConfigEntry
from .const import APP_NAMES, DOMAIN, JELLYFIN_APPS, MUSIC_APPS, PLACEHOLDER_TITLES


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
    _attr_media_image_remotely_accessible = True  # Pfad unverändert übernehmen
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
        """Auf Änderungen der Shield und von Jellyfin hören."""
        self._refresh()
        self.async_on_remove(self._monitor.add_listener(self._changed))
        tracker = async_track_state_change_filtered(
            self.hass,
            TrackStates(False, set(), {MEDIA_PLAYER_DOMAIN}),
            self._other_player_changed,
        )
        self.async_on_remove(tracker.async_remove)

    @callback
    def _changed(self) -> None:
        self._refresh()
        self.async_write_ha_state()

    @callback
    def _other_player_changed(self, event: Event[EventStateChangedData]) -> None:
        if self._monitor.playback.package in JELLYFIN_APPS and self._is_jellyfin(
            event.data["entity_id"]
        ):
            self._changed()

    def _is_jellyfin(self, entity_id: str) -> bool:
        entry = er.async_get(self.hass).async_get(entity_id)
        return entry is not None and entry.platform == "jellyfin"

    def _jellyfin_state(self) -> State | None:
        """Jellyfin-Sitzung dieser Shield. Ihr Name muss "Shield" enthalten."""
        found = [
            state
            for state in self.hass.states.async_all(MEDIA_PLAYER_DOMAIN)
            if state.state in (MediaPlayerState.PLAYING, MediaPlayerState.PAUSED)
            and "shield" in f"{state.entity_id} {state.name}".lower()
            and self._is_jellyfin(state.entity_id)
        ]
        return max(found, key=lambda state: state.last_updated, default=None)

    @callback
    def _refresh(self) -> None:
        """Alle Attribute aus dem aktuellen Status ableiten."""
        monitor = self._monitor
        playback = monitor.playback
        package = playback.package
        self._attr_available = monitor.available
        self._attr_state = MediaPlayerState(playback.state)
        self._attr_app_id = package
        self._attr_app_name = APP_NAMES.get(package, package) if package else None

        title = playback.title
        if package and title == PLACEHOLDER_TITLES.get(package):
            title = None
        music = package in MUSIC_APPS
        jellyfin = self._jellyfin_state() if package in JELLYFIN_APPS else None
        extra: dict[str, Any] = dict(jellyfin.attributes) if jellyfin else {}

        self._attr_media_title = extra.get("media_title") or title
        self._attr_media_artist = playback.subtitle if music else None
        self._attr_media_content_type = (
            MediaType.MUSIC if music else extra.get("media_content_type")
        )
        self._attr_media_series_title = extra.get("media_series_title")
        self._attr_media_season = extra.get("media_season")
        self._attr_media_episode = extra.get("media_episode")
        self._attr_media_duration = extra.get("media_duration")
        self._attr_media_image_url = extra.get("entity_picture")

        position: float | None = monitor.position
        updated: datetime | None = monitor.position_at
        if position is None:
            position = extra.get("media_position")
            updated = extra.get("media_position_updated_at")
        self._attr_media_position = None if position is None else int(position)
        self._attr_media_position_updated_at = updated

        self._attr_extra_state_attributes = {
            "foreground_app": monitor.foreground,
            "subtitle": None if music else playback.subtitle,
            "sessions": [f"{s.package}: {s.state}" for s in monitor.sessions],
        }
