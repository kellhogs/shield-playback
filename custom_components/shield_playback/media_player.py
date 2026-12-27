"""Media-Player-Entität."""

from __future__ import annotations

from collections.abc import Awaitable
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
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    EventStateChangedData,
    TrackStates,
    async_track_state_change_filtered,
)

from . import ShieldConfigEntry
from .adb import ShieldAdbError
from .const import (
    APP_NAMES,
    CAST_RECEIVER,
    DOMAIN,
    JELLYFIN_APPS,
    KEY_NEXT,
    KEY_PAUSE,
    KEY_PLAY,
    KEY_PREVIOUS,
    KEY_SLEEP,
    KEY_STOP,
    KEY_WAKEUP,
    MUSIC_APPS,
    PLACEHOLDER_TITLES,
)
from .session import ACTION_NEXT, ACTION_PREVIOUS, ACTION_STOP


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ShieldConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Entität anlegen."""
    async_add_entities([ShieldPlaybackPlayer(entry)])


class ShieldPlaybackPlayer(MediaPlayerEntity):
    """Zeigt an, was auf der Shield läuft, und steuert sie."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_device_class = MediaPlayerDeviceClass.TV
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

        self._jellyfin_id = jellyfin.entity_id if jellyfin else None
        self._sources = {
            name: app
            for app, name in APP_NAMES.items()
            if app in (monitor.installed or ()) and app != CAST_RECEIVER
        }
        self._attr_source_list = sorted(self._sources)
        self._attr_source = (
            APP_NAMES.get(monitor.foreground) if monitor.foreground else None
        )
        self._attr_supported_features = self._features(
            int(extra.get("supported_features", 0))
        )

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

    def _features(self, jellyfin_features: int) -> MediaPlayerEntityFeature:
        """Nur anbieten, was gerade möglich ist."""
        feature = MediaPlayerEntityFeature
        playback = self._monitor.playback
        if playback.state == MediaPlayerState.OFF:
            return feature.TURN_ON
        features = feature.TURN_ON | feature.TURN_OFF
        if self._sources:
            features |= feature.SELECT_SOURCE
        if playback.package:
            features |= feature.PLAY | feature.PAUSE
            for action, item in (
                (ACTION_STOP, feature.STOP),
                (ACTION_NEXT, feature.NEXT_TRACK),
                (ACTION_PREVIOUS, feature.PREVIOUS_TRACK),
            ):
                if playback.actions & action:
                    features |= item
        # ADB kann nicht an eine Stelle springen, der Jellyfin-Server schon
        if jellyfin_features & feature.SEEK:
            features |= feature.SEEK
        return features

    async def _command(self, command: Awaitable[None]) -> None:
        try:
            await command
        except ShieldAdbError as err:
            raise HomeAssistantError(f"Shield nicht erreichbar: {err}") from err
        self._monitor.refresh_soon()

    async def async_turn_on(self) -> None:
        """Aus dem Standby aufwecken."""
        await self._command(self._monitor.adb.key(KEY_WAKEUP))

    async def async_turn_off(self) -> None:
        """In den Standby schicken."""
        await self._command(self._monitor.adb.key(KEY_SLEEP))

    async def async_media_play(self) -> None:
        """Weiterspielen."""
        await self._command(self._monitor.adb.key(KEY_PLAY))

    async def async_media_pause(self) -> None:
        """Pausieren."""
        await self._command(self._monitor.adb.key(KEY_PAUSE))

    async def async_media_stop(self) -> None:
        """Beenden."""
        await self._command(self._monitor.adb.key(KEY_STOP))

    async def async_media_next_track(self) -> None:
        """Nächster Titel, je nach App auch vorspulen."""
        await self._command(self._monitor.adb.key(KEY_NEXT))

    async def async_media_previous_track(self) -> None:
        """Voriger Titel, je nach App auch zurückspulen."""
        await self._command(self._monitor.adb.key(KEY_PREVIOUS))

    async def async_media_seek(self, position: float) -> None:
        """An eine Stelle springen, über den Jellyfin-Server."""
        if self._jellyfin_id is None:
            raise HomeAssistantError("Springen geht nur bei Moonfin und Jellyfin")
        await self.hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            "media_seek",
            {"entity_id": self._jellyfin_id, "seek_position": position},
            blocking=True,
            context=self._context,
        )
        self._monitor.refresh_soon()

    async def async_select_source(self, source: str) -> None:
        """Eine App starten."""
        if source not in self._sources:
            raise HomeAssistantError(f"Unbekannte App: {source}")
        await self._command(self._monitor.adb.start_app(self._sources[source]))
