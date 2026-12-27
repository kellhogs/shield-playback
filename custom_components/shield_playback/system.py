"""Systemwerte der Shield auswerten. Reines Python, ohne Home Assistant."""

from __future__ import annotations

import re
from dataclasses import dataclass

DISPLAY_COMMAND = (
    "dumpsys display | grep -E"
    " 'mActiveModeId|mActiveSfDisplayMode|DisplayModeRecord|supportedModes|modeId'"
)
SYSTEM_COMMAND = (
    "echo '##DF'; df -k /data; echo '##THERMAL';"
    " dumpsys thermalservice 2>/dev/null | grep 'Temperature{'; echo '##ZONES';"
    " cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null; echo '##END'"
)
# Nur für den Diagnose-Download, wird nicht regelmäßig abgefragt
RAW_COMMANDS = {
    "display": "dumpsys display | grep -iE 'mode|hdr|color|fps' | head -60",
    "surfaceflinger": (
        "dumpsys SurfaceFlinger"
        " | grep -iE 'hdr|dolby|dataspace|colormode|refresh-rate|activeConfig|fps'"
        " | head -80"
    ),
    "audio_flinger": (
        "dumpsys media.audio_flinger"
        " | grep -iE 'output thread|format|sample rate|channel mask|standby|device'"
        " | head -80"
    ),
    "audio": "dumpsys audio | grep -iE 'encod|surround|hdmi|format' | head -60",
    "thermal": "dumpsys thermalservice | head -40",
    "zones": (
        "for z in /sys/class/thermal/thermal_zone*;"
        " do echo $(cat $z/type) $(cat $z/temp); done 2>&1 | head -30"
    ),
    "properties": "getprop | grep -iE 'hdmi|hdr|dolby|build.version' | head -40",
    "storage": "df -k /data",
}

_RE_ACTIVE_MODE = re.compile(r"mActiveModeId=(\d+)")
_RE_MODE_ID = re.compile(r"\bmodeId[ =](\d+)")
_RE_MODE = re.compile(r"\bid=(\d+), width=(\d+), height=(\d+), fps=([\d.]+)")
_RE_TEMPERATURE = re.compile(r"mValue=(-?[\d.]+), mType=(-?\d+)")
_TYPE_CPU = 0
_TYPE_SKIN = 3


@dataclass(frozen=True)
class Display:
    """Aktueller Bildmodus am HDMI-Ausgang."""

    width: int | None = None
    height: int | None = None
    refresh_rate: float | None = None


@dataclass(frozen=True)
class System:
    """Langsam veränderliche Werte."""

    free_bytes: int | None = None
    temperature: float | None = None


def parse_display(output: str) -> Display:
    """Aktiven Bildmodus aus `dumpsys display` lesen."""
    active = _RE_ACTIVE_MODE.search(output) or _RE_MODE_ID.search(output)
    if not active:
        return Display()
    for number, width, height, rate in _RE_MODE.findall(output):
        if number == active.group(1):
            return Display(int(width), int(height), round(float(rate), 3))
    return Display()


def parse_system(output: str) -> System:
    """Freien Speicher und Temperatur lesen."""
    sections: dict[str, list[str]] = {}
    current: list[str] = []
    for line in output.splitlines():
        if line.startswith("##"):
            current = sections.setdefault(line.strip(), [])
        else:
            current.append(line)

    free = None
    for line in sections.get("##DF", []):
        if match := re.search(r"\s\d+\s+\d+\s+(\d+)\s+\d+%", line):
            free = int(match.group(1)) * 1024

    by_type: dict[int, list[float]] = {}
    for value, kind in _RE_TEMPERATURE.findall(
        "\n".join(sections.get("##THERMAL", []))
    ):
        by_type.setdefault(int(kind), []).append(float(value))
    candidates = (
        by_type.get(_TYPE_CPU)
        or by_type.get(_TYPE_SKIN)
        or [
            int(line) / 1000
            for line in sections.get("##ZONES", [])
            if line.strip().lstrip("-").isdigit()
        ]
    )
    plausible = [value for value in candidates if 1 <= value <= 130]
    return System(free, round(max(plausible), 1) if plausible else None)
