"""Sensoren für Bild, Ton und Zustand der Shield."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfFrequency,
    UnitOfInformation,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ShieldConfigEntry
from .entity import ShieldEntity
from .monitor import ShieldMonitor


@dataclass(frozen=True, kw_only=True)
class ShieldSensorDescription(SensorEntityDescription):
    """Beschreibung samt Wertquelle."""

    value: Callable[[ShieldMonitor], str | float | datetime | None]


def _resolution(monitor: ShieldMonitor) -> str | None:
    display = monitor.display
    return f"{display.width}x{display.height}" if display.width else None


SENSORS = (
    ShieldSensorDescription(
        key="resolution",
        translation_key="resolution",
        icon="mdi:monitor-screenshot",
        value=_resolution,
    ),
    ShieldSensorDescription(
        key="refresh_rate",
        translation_key="refresh_rate",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        suggested_display_precision=2,
        value=lambda monitor: monitor.display.refresh_rate,
    ),
    ShieldSensorDescription(
        key="sound_mode",
        translation_key="sound_mode",
        icon="mdi:surround-sound",
        value=lambda monitor: monitor.sound_mode,
    ),
    ShieldSensorDescription(
        key="temperature",
        translation_key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda monitor: monitor.system.temperature,
    ),
    ShieldSensorDescription(
        key="free_storage",
        translation_key="free_storage",
        icon="mdi:harddisk",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda monitor: monitor.system.free_bytes,
    ),
    ShieldSensorDescription(
        key="last_boot",
        translation_key="last_boot",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda monitor: monitor.booted_at,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ShieldConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    async_add_entities(ShieldSensor(entry, item) for item in SENSORS)


class ShieldSensor(ShieldEntity, SensorEntity):
    """Ein Messwert der Shield."""

    entity_description: ShieldSensorDescription

    def __init__(
        self, entry: ShieldConfigEntry, description: ShieldSensorDescription
    ) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | float | datetime | None:
        """Aktueller Wert."""
        return self.entity_description.value(self._monitor)
