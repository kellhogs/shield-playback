"""Shield Playback: zuverlässiger Wiedergabestatus der NVIDIA Shield."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant

from .adb import ShieldAdb, load_signer
from .monitor import ShieldMonitor

type ShieldConfigEntry = ConfigEntry[ShieldMonitor]

PLATFORMS = [Platform.BINARY_SENSOR, Platform.MEDIA_PLAYER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ShieldConfigEntry) -> bool:
    """Eintrag einrichten. Eine ausgeschaltete Shield ist kein Fehler."""
    signer = await hass.async_add_executor_job(
        load_signer, hass.config.path(".storage")
    )
    monitor = ShieldMonitor(
        ShieldAdb(entry.data[CONF_HOST], entry.data[CONF_PORT], signer)
    )
    entry.runtime_data = monitor
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, monitor.run(), "shield_playback_monitor")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ShieldConfigEntry) -> bool:
    """Eintrag entladen. Die Schleife beendet Home Assistant selbst."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
