"""Auswertung der Android-Media-Sessions. Reines Python, ohne Home Assistant."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

PLAYING = "playing"
PAUSED = "paused"
BUFFERING = "buffering"
IDLE = "idle"
OFF = "off"

# android.media.session.PlaybackState
_STATE_BY_CODE = {
    2: PAUSED,
    3: PLAYING,
    4: PLAYING,  # Vorspulen
    5: PLAYING,  # Zurückspulen
    6: BUFFERING,
    8: BUFFERING,  # Verbindungsaufbau
    9: BUFFERING,  # Titelsprünge
    10: BUFFERING,
    11: BUFFERING,
}
_RANK = {PLAYING: 0, BUFFERING: 1, PAUSED: 2, IDLE: 3}

# android.media.session.PlaybackState.ACTION_*
ACTION_STOP = 1
ACTION_PREVIOUS = 16
ACTION_NEXT = 32

MARK_POWER = "##POWER"
MARK_UPTIME = "##UPTIME"
MARK_FOREGROUND = "##FOREGROUND"
MARK_MEDIA = "##MEDIA"
MARK_END = "##END"

_RE_STATE_OLD = re.compile(r"^state=PlaybackState\s*\{\s*state=(?:[A-Z_]+\()?(\d+)")
_RE_POSITION = re.compile(r"[{ ]position=(-?\d+)")
_RE_UPDATED = re.compile(r"[{ ]updated=(\d+)")
_RE_SPEED = re.compile(r"[{ ]speed=(-?\d+(?:\.\d+)?)")
_RE_ACTIONS = re.compile(r"[{ ]actions=(\d+)")
_RE_COMPONENT = re.compile(r"\bu\d+ ([A-Za-z0-9_.]+)/")


@dataclass(frozen=True)
class Session:
    """Eine aktive Media-Session."""

    package: str
    state: str
    title: str | None = None
    subtitle: str | None = None
    position: float | None = None  # Sekunden, wie von der App gemeldet
    updated: float | None = None  # Laufzeit der Shield bei dieser Meldung
    speed: float = 1.0
    actions: int = 0  # was die App erlaubt, siehe PlaybackState.ACTION_*


@dataclass(frozen=True)
class Reading:
    """Ergebnis einer Abfrage."""

    awake: bool
    sessions: tuple[Session, ...] = ()
    foreground: str | None = None  # None: diesmal nicht abgefragt oder unbekannt
    uptime: float | None = None  # Sekunden seit dem Start der Shield
    dreaming: bool = False


@dataclass(frozen=True)
class Playback:
    """Der gemeldete Wiedergabestatus."""

    state: str = IDLE
    package: str | None = None
    title: str | None = None
    subtitle: str | None = None
    actions: int = 0


def build_command(with_foreground: bool) -> str:
    """Shell-Befehl für eine Abfrage. Filtert schon auf der Shield."""
    parts = [f"echo '{MARK_POWER}'", "dumpsys power | grep mWakefulness="]
    if with_foreground:
        parts += [
            f"echo '{MARK_FOREGROUND}'",
            "dumpsys activity activities | grep -m1 'ResumedActivity.*u[0-9]'",
        ]
    parts += [
        f"echo '{MARK_UPTIME}'",
        "cat /proc/uptime",
        f"echo '{MARK_MEDIA}'",
        "dumpsys media_session | grep -E '^ +(package=|active=|state=|metadata:)'",
        f"echo '{MARK_END}'",
    ]
    return "; ".join(parts)


def parse_output(output: str | None) -> Reading | None:
    """Antwort der Shield auswerten. None, wenn sie unvollständig ist."""
    if not output or MARK_END not in output:
        return None
    sections: dict[str, list[str]] = {}
    current: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        if line.startswith("##"):
            current = sections.setdefault(line, [])
        elif line:
            current.append(line)

    power = " ".join(sections.get(MARK_POWER, []))
    if "mWakefulness=" not in power:
        return None
    # "Dreaming" ist der Bildschirmschoner: Die Shield ist dabei an.
    awake = "=Awake" in power or "=Dreaming" in power

    foreground = None
    if match := _RE_COMPONENT.search(" ".join(sections.get(MARK_FOREGROUND, []))):
        foreground = match.group(1)
    try:
        uptime = float(sections[MARK_UPTIME][0].split()[0])
    except (KeyError, IndexError, ValueError):
        uptime = None
    return Reading(
        awake,
        tuple(parse_sessions(sections.get(MARK_MEDIA, []))),
        foreground,
        uptime,
        "=Dreaming" in power,
    )


def parse_sessions(lines: list[str]) -> list[Session]:
    """Alle aktiven Sessions lesen, auch solche ohne Titel (z. B. Netflix)."""
    sessions: list[Session] = []
    block: dict[str, Any] | None = None

    def finish() -> None:
        if block and block.get("active") == "true":
            sessions.append(
                Session(
                    block["package"],
                    block.get("state", IDLE),
                    block.get("title"),
                    block.get("subtitle"),
                    block.get("position"),
                    block.get("updated"),
                    block.get("speed", 1.0),
                    block.get("actions", 0),
                )
            )

    for raw in lines:
        line = raw.strip()
        if line.startswith("package="):
            finish()
            block = {"package": line[8:].strip()}
        elif block is None:
            continue
        elif line.startswith("active="):
            block["active"] = line[7:].strip()
        elif line.startswith("state="):
            if match := _RE_STATE_OLD.match(line):
                block["state"] = _STATE_BY_CODE.get(int(match.group(1)), IDLE)
            if (match := _RE_POSITION.search(line)) and int(match.group(1)) >= 0:
                block["position"] = int(match.group(1)) / 1000
            if match := _RE_UPDATED.search(line):
                block["updated"] = int(match.group(1)) / 1000
            if match := _RE_SPEED.search(line):
                block["speed"] = float(match.group(1))
            if match := _RE_ACTIONS.search(line):
                block["actions"] = int(match.group(1))
        elif line.startswith("metadata:") and "description=" in line:
            block["title"], block["subtitle"] = split_description(
                line.split("description=", 1)[1]
            )
    finish()
    return sessions


def split_description(text: str) -> tuple[str | None, str | None]:
    """Titel und Untertitel aus "Titel, Untertitel, Beschreibung" lesen.

    Android setzt die Teile ohne Maskierung zusammen. Mit zusätzlichen Kommas
    ist die Trennung nur eindeutig, wenn die Beschreibung fehlt.
    """
    parts = [part.strip() for part in text.split(", ")]
    if len(parts) > 3:
        if parts[-1] != "null":
            return _clean(parts[0]), None
        return _clean(", ".join(parts[:-2])), _clean(parts[-2])
    return _clean(parts[0]), _clean(parts[1]) if len(parts) > 1 else None


def _clean(text: str) -> str | None:
    return None if text in ("", "null") else text


def current_position(session: Session, uptime: float | None) -> float | None:
    """Position zum Zeitpunkt der Abfrage hochrechnen."""
    if session.position is None:
        return None
    if session.state != PLAYING or uptime is None or not session.updated:
        return session.position
    elapsed = uptime - session.updated
    if not 0 <= elapsed <= 86400:
        return session.position
    return max(0.0, session.position + elapsed * session.speed)


class PlaybackTracker:
    """Entscheidet, welche Session zählt.

    Regeln:
    1. Eine laufende Wiedergabe gewinnt immer, egal ob sie einen Titel hat.
    2. Danach bleibt die App maßgeblich, die zuletzt gespielt hat.
    3. Pausierte Sessions anderer Apps (z. B. ein altes Spotify-Lied) werden
       ignoriert, außer die App ist gerade im Vordergrund.
    """

    def __init__(self) -> None:
        self.playback = Playback()
        self.foreground: str | None = None
        self.position: float | None = None
        self._current: str | None = None
        self._uptime: float | None = None

    def update(self, reading: Reading) -> Playback:
        """Neue Abfrage übernehmen und den Status zurückgeben."""
        self.position = None
        self._uptime = reading.uptime
        if not reading.awake:
            self._current = None
            self.foreground = None
            self.playback = Playback(OFF)
            return self.playback

        if reading.foreground:
            self.foreground = reading.foreground

        by_package: dict[str, Session] = {}
        for session in reading.sessions:
            known = by_package.get(session.package)
            if known is None or _RANK[session.state] < _RANK[known.state]:
                by_package[session.package] = session

        playing = [s for s in by_package.values() if s.state == PLAYING]
        if playing:
            packages = [s.package for s in playing]
            for wanted in (self.foreground, self._current, packages[0]):
                if wanted in packages:
                    self._current = wanted
                    break
            return self._report(by_package[self._current], PLAYING)

        session = by_package.get(self._current) if self._current else None
        if session is None or session.state == IDLE:
            other = by_package.get(self.foreground) if self.foreground else None
            if other is not None and other.state != IDLE:
                session = other
        if session is None:
            self._current = None
            self.playback = Playback(IDLE)
            return self.playback

        state = session.state
        if (
            state == BUFFERING
            and self.playback.package == session.package
            and self.playback.state in (PLAYING, PAUSED)
        ):
            state = self.playback.state  # Nachladen ist weder Pause noch Start
        return self._report(session, state)

    def _report(self, session: Session, state: str) -> Playback:
        if state == IDLE:
            self.playback = Playback(IDLE)
        else:
            self.playback = Playback(
                state,
                session.package,
                session.title,
                session.subtitle,
                session.actions,
            )
            self.position = current_position(session, self._uptime)
        return self.playback
