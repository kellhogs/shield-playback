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
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
)

from . import ShieldConfigEntry
from .const import CONF_RECEIVER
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
    entities: list[SensorEntity] = [ShieldSensor(entry, item) for item in SENSORS]
    if receiver := entry.options.get(CONF_RECEIVER):
        entities.append(SoundModeSensor(entry, receiver))
    async_add_entities(entities)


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


class SoundModeSensor(ShieldEntity, SensorEntity):
    """Tonmodus des AV-Receivers. Er weiß am besten, was wirklich ankommt."""

    _attr_translation_key = "sound_mode"
    _attr_icon = "mdi:surround-sound"

    def __init__(self, entry: ShieldConfigEntry, receiver: str) -> None:
        super().__init__(entry, "sound_mode")
        self._receiver = receiver

    async def async_added_to_hass(self) -> None:
        """Auf den Receiver hören."""
        await super().async_added_to_hass()

        @callback
        def changed(event: Event[EventStateChangedData]) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_state_change_event(self.hass, [self._receiver], changed)
        )

    @property
    def available(self) -> bool:
        """Hängt am Receiver, nicht an der Shield."""
        state = self.hass.states.get(self._receiver)
        return state is not None and state.state != "unavailable"

    @property
    def native_value(self) -> str | None:
        """Genauer Tonmodus, sonst der allgemeine."""
        state = self.hass.states.get(self._receiver)
        if state is None or state.state in ("off", "standby"):
            return None
        raw = state.attributes.get("sound_mode_raw")
        return raw or state.attributes.get("sound_mode")
