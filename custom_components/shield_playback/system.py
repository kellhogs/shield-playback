"""Systemwerte der Shield auswerten. Reines Python, ohne Home Assistant."""

from __future__ import annotations

import re
from dataclasses import dataclass

DISPLAY_COMMAND = (
    "dumpsys display | grep -E"
    " 'mActiveModeId|mActiveSfDisplayMode|DisplayModeRecord|supportedModes|modeId';"
    " dumpsys SurfaceFlinger"
    " | grep -E 'Current color mode|hasProtectedContent=.*dataspace=0x2 '"
)
AUDIO_COMMAND = (
    "dumpsys media.audio_flinger"
    " | grep -E 'Output thread|Standby:|HAL format:|Processing format:|Channel mask:|HW Device'"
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
    # Auf der Suche nach einem Merkmal für Dolby Vision
    "composer": (
        "dumpsys SurfaceFlinger | sed -n '/h\\/w composer state/,$p'"
        " | grep -vE '^ +\\[ *[0-9]+\\] - ' | head -150"
    ),
    "codec_log": (
        "logcat -d -t 8000 | grep -iE"
        " 'dovi|dolby.?vision|dvhe|dvh1|OMX\\.Nvidia|c2\\.nv|hdr|infoframe' | tail -80"
    ),
    "codec_metrics": (
        "dumpsys media.metrics | grep -iE 'codec' | grep -i video | tail -15"
    ),
    "codec_resources": "dumpsys media.resource_manager | head -60",
    "codec_player": (
        "dumpsys media.player | grep -iE 'mime|video|codec|dovi' | head -60"
    ),
    "video_properties": "getprop | grep -iE 'dv|dovi|vision|video|display' | head -60",
    "services": "service list | grep -iE 'nv|hdr|display|dolby|hdmi' | head -30",
    "kernel": (
        "timeout 6 find /sys/class /sys/devices/platform -maxdepth 6"
        " '(' -iname '*hdr*' -o -iname '*dovi*' -o -iname '*dolby*'"
        " -o -iname '*hdmi*' ')' 2>/dev/null | head -20"
    ),
}

_RE_ACTIVE_MODE = re.compile(r"mActiveModeId=(\d+)")
_RE_MODE_ID = re.compile(r"\bmodeId[ =](\d+)")
_RE_MODE = re.compile(r"\bid=(\d+), width=(\d+), height=(\d+), fps=([\d.]+)")
# So kennzeichnet die Shield geschütztes Video, bei SDR genauso wie bei Dolby Vision
_RE_UNCLEAR_LAYER = re.compile(r"hasProtectedContent=.*dataspace=0x2 ")
_RE_COLOR_MODE = re.compile(r"Current color mode: (?:ColorMode::)?(\w+)")
# Bei durchgereichtem Ton meldet "HAL format" nur PCM als Hülle, z. B. bei
# TrueHD. Das echte Format steht dann in "Processing format".
_RE_AUDIO_FORMAT = re.compile(r"(?:HAL|Processing) format:.*?AUDIO_FORMAT_(\w+)")
_RE_AUDIO_CHANNELS = re.compile(r"Channel mask: 0x([0-9a-fA-F]+)")
_AUDIO_FORMATS = {
    "AC3": "Dolby Digital",
    "E_AC3": "Dolby Digital Plus",
    "E_AC3_JOC": "Dolby Atmos (Dolby Digital Plus)",
    "AC4": "Dolby AC-4",
    "DOLBY_TRUEHD": "Dolby TrueHD",
    "MAT": "Dolby MAT",
    "DTS": "DTS",
    "DTS_HD": "DTS-HD",
    "IEC61937": "Bitstream",
}
_CHANNELS = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}
_RE_TEMPERATURE = re.compile(r"mValue=(-?[\d.]+), mType=(-?\d+)")
_TYPE_CPU = 0
_TYPE_SKIN = 3


@dataclass(frozen=True)
class Display:
    """Aktueller Bildmodus am HDMI-Ausgang."""

    width: int | None = None
    height: int | None = None
    refresh_rate: float | None = None
    hdr: str | None = None


@dataclass(frozen=True)
class System:
    """Langsam veränderliche Werte."""

    free_bytes: int | None = None
    temperature: float | None = None


def parse_display(output: str) -> Display:
    """Aktiven Bildmodus aus `dumpsys display` lesen."""
    hdr = _parse_hdr(output)
    active = _RE_ACTIVE_MODE.search(output) or _RE_MODE_ID.search(output)
    if not active:
        return Display(hdr=hdr)
    for number, width, height, rate in _RE_MODE.findall(output):
        if number == active.group(1):
            return Display(int(width), int(height), round(float(rate), 3), hdr)
    return Display(hdr=hdr)


def _parse_hdr(output: str) -> str | None:
    """Dynamikumfang aus dem Farbmodus von SurfaceFlinger ableiten."""
    if not (match := _RE_COLOR_MODE.search(output)):
        return None
    mode = match.group(1).upper()
    if "DOLBY" in mode:
        return "Dolby Vision"
    if "HLG" in mode:
        return "HLG"
    if "PQ" in mode:
        return "HDR10"
    return None if _RE_UNCLEAR_LAYER.search(output) else "SDR"


def parse_audio(output: str) -> str | None:
    """Tonformat der gerade aktiven Ausgabe aus `media.audio_flinger` lesen."""
    pcm = None
    # Hinter den laufenden Ausgaben folgt das Protokoll der Hardware
    threads = output.split("HW Device")[0]
    for block in threads.split("Output thread")[1:]:
        if "Standby: no" not in block:
            continue
        names = _RE_AUDIO_FORMAT.findall(block)
        if not names:
            continue
        for name in names:
            if not name.startswith("PCM"):
                return _AUDIO_FORMATS.get(name, name)
        channels = _RE_AUDIO_CHANNELS.search(block)
        count = int(channels.group(1), 16).bit_count() if channels else 0
        if pcm is None or count > pcm:
            pcm = count
    if pcm is None:
        return None
    return f"PCM {_CHANNELS.get(pcm, f'{pcm} Kanäle')}" if pcm else "PCM"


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
