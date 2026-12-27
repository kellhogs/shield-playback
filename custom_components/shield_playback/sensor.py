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
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from . import ShieldConfigEntry
from .const import DOMAIN
from .entity import ShieldEntity
from .monitor import ShieldMonitor
from .sources import active_receiver

RECEIVER_SOUND_MODE = "receiver_sound_mode"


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
        key="hdr",
        translation_key="hdr",
        icon="mdi:hdr",
        value=lambda monitor: monitor.display.hdr,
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
    entities: list[SensorEntity] = [ShieldSensor(entry, item) for item in SENSORS]
    if receiver := active_receiver(hass, entry.options):
        entities.append(ReceiverSoundModeSensor(entry, receiver))
    else:
        # Abgeschaltet: keinen toten Sensor zurücklassen
        registry = er.async_get(hass)
        unique_id = f"{entry.entry_id}_{RECEIVER_SOUND_MODE}"
        if entity_id := registry.async_get_entity_id("sensor", DOMAIN, unique_id):
            registry.async_remove(entity_id)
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


class ReceiverSoundModeSensor(ShieldEntity, SensorEntity):
    """Tonmodus, mit dem der AV-Receiver den Ton wiedergibt."""

    _attr_translation_key = RECEIVER_SOUND_MODE
    _attr_icon = "mdi:audio-video"

    def __init__(self, entry: ShieldConfigEntry, receiver: str) -> None:
        super().__init__(entry, RECEIVER_SOUND_MODE)
        self._receiver = receiver

    async def async_added_to_hass(self) -> None:
        """Auf den Receiver hören, nicht auf die Shield."""

        @callback
        def changed(_event: Event) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_state_change_event(self.hass, [self._receiver], changed)
        )

    @property
    def available(self) -> bool:
        """Verfügbar, solange der Receiver an ist."""
        state = self.hass.states.get(self._receiver)
        return state is not None and state.state not in (
            "off",
            "standby",
            "unavailable",
            "unknown",
        )

    @property
    def native_value(self) -> str | None:
        """Genauer Modus, falls der Receiver ihn meldet."""
        if (state := self.hass.states.get(self._receiver)) is None:
            return None
        return state.attributes.get("sound_mode_raw") or state.attributes.get(
            "sound_mode"
        )

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Eingang, zu dem der Tonmodus gehört."""
        state = self.hass.states.get(self._receiver)
        return {"source": state.attributes.get("source") if state else None}
