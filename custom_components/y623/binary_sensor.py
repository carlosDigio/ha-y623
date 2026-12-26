"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import OFFLINE_AFTER
from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity

DIAG = EntityCategory.DIAGNOSTIC


@dataclass(frozen=True, kw_only=True)
class Y623BinaryDescription(BinarySensorEntityDescription):
    value: Callable[[dict], bool]


SENSORS = (
    Y623BinaryDescription(
        key="person",
        device_class=BinarySensorDeviceClass.OCCUPANCY,
        value=lambda d: bool(d["person"]),
    ),
    Y623BinaryDescription(
        key="video",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=DIAG,
        value=lambda d: bool(d["video"]),
    ),
    Y623BinaryDescription(
        key="detector",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=DIAG,
        value=lambda d: bool(d["detector"] and d["config"]["surveillance"]
                             and not d["config"]["privacy"]),
    ),
    Y623BinaryDescription(
        key="recording_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        value=lambda d: bool(d["sd"]["recording"]),
    ),
    Y623BinaryDescription(
        key="sd_present",
        device_class=BinarySensorDeviceClass.PLUG,
        entity_category=DIAG,
        value=lambda d: bool(d["sd"]["present"]),
    ),
    Y623BinaryDescription(
        key="sd_mounted",
        entity_category=DIAG,
        value=lambda d: bool(d["sd"]["mounted"]),
    ),
    Y623BinaryDescription(
        key="sd_writable",
        entity_category=DIAG,
        value=lambda d: bool(d["sd"]["writable"]),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [Y623BinarySensor(coordinator, d) for d in SENSORS]
        + [Y623Alert(coordinator)]
    )


class Y623BinarySensor(Y623Entity, BinarySensorEntity):
    entity_description: Y623BinaryDescription

    def __init__(
        self, coordinator: Y623Coordinator, description: Y623BinaryDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        return self.entity_description.value(self.coordinator.data)


class Y623Alert(Y623Entity, BinarySensorEntity):
    """On when the camera is silent for 3 minutes or reports a problem."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: Y623Coordinator) -> None:
        super().__init__(coordinator, "alert")

    @property
    def available(self) -> bool:
        return True  # it has to work precisely when the camera does not

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        @callback
        def tick(now: datetime) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_time_interval(self.hass, tick, timedelta(seconds=30))
        )

    def _problems(self) -> list[str]:
        if dt_util.utcnow() - self.coordinator.last_success > OFFLINE_AFTER:
            return ["offline"]
        data = self.coordinator.data
        return data["problems"] if data else []

    @property
    def is_on(self) -> bool:
        return bool(self._problems())

    @property
    def extra_state_attributes(self) -> dict:
        return {"problems": self._problems()}
