"""Diagnose-Download zur Fehlersuche."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import ShieldConfigEntry
from .adb import ShieldAdbError
from .system import RAW_COMMANDS


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ShieldConfigEntry
) -> dict[str, Any]:
    """Auswertung, letzte Rohantwort und zusätzliche Rohdaten der Shield."""
    monitor = entry.runtime_data
    result = {
        "available": monitor.available,
        "last_error": monitor.last_error,
        "playback": asdict(monitor.playback),
        "foreground": monitor.foreground,
        "dreaming": monitor.dreaming,
        "display": asdict(monitor.display),
        "sound_mode": monitor.sound_mode,
        "system": asdict(monitor.system),
        "sessions": [asdict(s) for s in monitor.sessions],
        "last_audio": monitor.last_audio.splitlines(),
        "last_output": (monitor.adb.last_output or "").splitlines(),
    }
    raw: dict[str, list[str] | str] = {}
    if monitor.available and monitor.playback.state != "off":
        for name, command in RAW_COMMANDS.items():
            try:
                output = await monitor.adb.shell(command)
            except ShieldAdbError as err:
                raw[name] = f"Fehler: {err}"
            else:
                raw[name] = [line[:600] for line in output.splitlines()]
    return {**result, "raw": raw}
