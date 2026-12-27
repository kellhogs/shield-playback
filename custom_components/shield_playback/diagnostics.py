"""Diagnose-Download zur Fehlersuche."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import ShieldConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ShieldConfigEntry
) -> dict[str, Any]:
    """Letzte Rohantwort und deren Auswertung."""
    monitor = entry.runtime_data
    return {
        "available": monitor.available,
        "last_error": monitor.last_error,
        "playback": asdict(monitor.playback),
        "foreground": monitor.foreground,
        "sessions": [asdict(s) for s in monitor.sessions],
        "last_output": (monitor.adb.last_output or "").splitlines(),
    }
