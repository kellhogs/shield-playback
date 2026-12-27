"""Hintergrundschleife, die die Shield abfragt."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from .adb import ShieldAdb, ShieldAdbError, ShieldAuthError
from .const import (
    FOREGROUND_EVERY,
    OUTPUT_EVERY,
    POLL_ASLEEP,
    POLL_AWAKE,
    POSITION_TOLERANCE,
    RETRY_MAX,
    RETRY_MIN,
    SCREENSAVER_APP,
    SYSTEM_EVERY,
    UNAVAILABLE_AFTER,
)
from .session import Playback, PlaybackTracker, Session
from .system import (
    AUDIO_COMMAND,
    DISPLAY_COMMAND,
    SYSTEM_COMMAND,
    Display,
    System,
    parse_audio,
    parse_display,
    parse_system,
)

_LOGGER = logging.getLogger(__name__)


class ShieldMonitor:
    """Hält den aktuellen Wiedergabestatus und meldet Änderungen."""

    def __init__(self, adb: ShieldAdb) -> None:
        self.adb = adb
        self.tracker = PlaybackTracker()
        self.available = False
        self.sessions: tuple[Session, ...] = ()
        self.last_error: str | None = None
        self.position: float | None = None
        self.position_at: datetime | None = None
        self._position_clock = 0.0
        self._last_success: float | None = None
        self._listeners: list[Callable[[], None]] = []
        self._polls = 0
        self._wake = asyncio.Event()
        self.installed: set[str] | None = None
        self.dreaming = False
        self.display = Display()
        self.last_audio = ""
        self.system = System()
        self.sound_mode: str | None = None
        self.booted_at: datetime | None = None
        self._output_due = 0.0
        self._system_due = 0.0

    @property
    def playback(self) -> Playback:
        """Aktueller Status."""
        return self.tracker.playback

    @property
    def foreground(self) -> str | None:
        """App im Vordergrund."""
        return self.tracker.foreground

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Bei Änderungen benachrichtigen. Gibt die Abmeldung zurück."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _snapshot(self) -> tuple:
        return (
            self.available,
            self.playback,
            self.foreground,
            [(s.package, s.state) for s in self.sessions],
            self.position_at,
            self.installed,
            self.dreaming,
            self.display,
            self.system,
            self.sound_mode,
            self.booted_at,
        )

    async def poll_once(self) -> None:
        """Einmal abfragen und bei einer Änderung melden."""
        before = self._snapshot()
        with_foreground = self._polls % FOREGROUND_EVERY == 0
        try:
            reading = await self.adb.read(with_foreground)
        except ShieldAdbError as err:
            self.last_error = str(err)
            self._polls = 0
            if (
                self._last_success is None
                or time.monotonic() - self._last_success >= UNAVAILABLE_AFTER
            ):
                if self.available:
                    _LOGGER.warning("Shield nicht erreichbar: %s", err)
                self.available = False
            if self._snapshot() != before:
                self._notify()
            raise
        self._polls += 1
        self._last_success = time.monotonic()
        self.last_error = None
        self.available = True
        self.sessions = reading.sessions if reading.awake else ()
        previous = self.playback
        self.tracker.update(reading)
        self._update_position(previous)
        self.dreaming = reading.awake and (
            reading.dreaming or self.foreground == SCREENSAVER_APP
        )
        self._update_boot_time(reading.uptime)
        await self._read_extras(reading.awake)
        if self.installed is None and reading.awake:
            try:
                self.installed = await self.adb.installed_packages()
            except ShieldAdbError as err:
                _LOGGER.debug("App-Liste nicht lesbar: %s", err)
        if self._snapshot() != before:
            self._notify()

    async def _read_extras(self, awake: bool) -> None:
        """Bild, Ton und Systemwerte in größeren Abständen lesen."""
        if not awake:
            self.display = Display()
            self.sound_mode = None
            self._output_due = 0.0
            return
        now = time.monotonic()
        try:
            if now >= self._output_due:
                self._output_due = now + OUTPUT_EVERY
                self.display = parse_display(await self.adb.shell(DISPLAY_COMMAND))
                self.last_audio = await self.adb.shell(AUDIO_COMMAND)
                self.sound_mode = parse_audio(self.last_audio)
            if now >= self._system_due:
                self._system_due = now + SYSTEM_EVERY
                self.system = parse_system(await self.adb.shell(SYSTEM_COMMAND))
        except ShieldAdbError as err:
            _LOGGER.debug("Zusatzwerte nicht lesbar: %s", err)

    def _update_boot_time(self, uptime: float | None) -> None:
        if uptime is None:
            return
        booted = datetime.now(UTC) - timedelta(seconds=uptime)
        if self.booted_at is None or abs(booted - self.booted_at) > timedelta(
            minutes=1
        ):
            self.booted_at = booted.replace(microsecond=0)

    def refresh_soon(self) -> None:
        """Nach einem Befehl nicht auf die nächste Abfrage warten."""
        self._polls = 0
        self._wake.set()

    def _update_position(self, previous: Playback) -> None:
        """Position nur neu melden, wenn sie nicht einfach weitergelaufen ist."""
        now = time.monotonic()
        position = self.tracker.position
        if position is None:
            self.position = self.position_at = None
            return
        same = replace(self.playback, actions=0) == replace(previous, actions=0)
        if self.position is not None and same:
            expected = self.position
            if self.playback.state == "playing":
                expected += now - self._position_clock
            if abs(position - expected) < POSITION_TOLERANCE:
                return
        self.position = position
        self.position_at = datetime.now(UTC)
        self._position_clock = now

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    async def run(self) -> None:
        """Endlosschleife."""
        retry = RETRY_MIN
        try:
            while True:
                try:
                    await self.poll_once()
                except ShieldAuthError:
                    delay = RETRY_MAX  # nicht ständig am Fernseher nachfragen
                except ShieldAdbError as err:
                    _LOGGER.debug("Abfrage fehlgeschlagen: %s", err)
                    delay = retry
                    retry = min(retry * 2, RETRY_MAX)
                except Exception:
                    _LOGGER.exception("Unerwarteter Fehler bei der Abfrage")
                    delay = RETRY_MAX
                else:
                    retry = RETRY_MIN
                    delay = POLL_ASLEEP if self.playback.state == "off" else POLL_AWAKE
                try:
                    async with asyncio.timeout(delay):
                        await self._wake.wait()
                except TimeoutError:
                    pass
                self._wake.clear()
        finally:
            await self.adb.close()
