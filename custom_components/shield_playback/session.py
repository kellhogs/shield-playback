"""Auswertung der Android-Media-Sessions. Reines Python, ohne Home Assistant."""

from __future__ import annotations

import re
from dataclasses import dataclass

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

MARK_POWER = "##POWER"
MARK_FOREGROUND = "##FOREGROUND"
MARK_MEDIA = "##MEDIA"
MARK_END = "##END"

_RE_STATE_OLD = re.compile(r"^state=PlaybackState\s*\{\s*state=(?:[A-Z_]+\()?(\d+)")
_RE_COMPONENT = re.compile(r"\bu\d+ ([A-Za-z0-9_.]+)/")


@dataclass(frozen=True)
class Session:
    """Eine aktive Media-Session."""

    package: str
    state: str
    title: str | None = None


@dataclass(frozen=True)
class Reading:
    """Ergebnis einer Abfrage."""

    awake: bool
    sessions: tuple[Session, ...] = ()
    foreground: str | None = None  # None: diesmal nicht abgefragt oder unbekannt


@dataclass(frozen=True)
class Playback:
    """Der gemeldete Wiedergabestatus."""

    state: str = IDLE
    package: str | None = None
    title: str | None = None


def build_command(with_foreground: bool) -> str:
    """Shell-Befehl für eine Abfrage. Filtert schon auf der Shield."""
    parts = [f"echo '{MARK_POWER}'", "dumpsys power | grep -m1 mWakefulness="]
    if with_foreground:
        parts += [
            f"echo '{MARK_FOREGROUND}'",
            "dumpsys activity activities | grep -m1 'ResumedActivity.*u[0-9]'",
        ]
    parts += [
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
    return Reading(
        awake, tuple(parse_sessions(sections.get(MARK_MEDIA, []))), foreground
    )


def parse_sessions(lines: list[str]) -> list[Session]:
    """Alle aktiven Sessions lesen, auch solche ohne Titel (z. B. Netflix)."""
    sessions: list[Session] = []
    block: dict[str, str | None] | None = None

    def finish() -> None:
        if block and block.get("active") == "true":
            sessions.append(
                Session(
                    block["package"] or "",
                    block.get("state") or IDLE,
                    block.get("title"),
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
        elif line.startswith("metadata:") and "description=" in line:
            title = line.split("description=", 1)[1].split(", ", 1)[0].strip()
            block["title"] = title if title not in ("", "null") else None
    finish()
    return sessions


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
        self._current: str | None = None

    def update(self, reading: Reading) -> Playback:
        """Neue Abfrage übernehmen und den Status zurückgeben."""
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
            self.playback = Playback(state, session.package, session.title)
        return self.playback
