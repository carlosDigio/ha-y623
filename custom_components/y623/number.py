"""Detector, recorder and video numbers."""

from __future__ import annotations

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity


def _number(key: str, low: int, high: int, step: int, unit: str | None):
    return NumberEntityDescription(
        key=key,
        native_min_value=low,
        native_max_value=high,
        native_step=step,
        native_unit_of_measurement=unit,
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
    )


NUMBERS = (
    _number("threshold", 20, 95, 1, PERCENTAGE),
    _number("interval_ms", 250, 2000, 50, UnitOfTime.MILLISECONDS),
    _number("frames_on", 1, 10, 1, None),
    _number("hold_s", 1, 120, 1, UnitOfTime.SECONDS),
    _number("segment_s", 60, 900, 30, UnitOfTime.SECONDS),
    _number("fps", 5, 30, 1, "fps"),
    _number("mic_gain", 0, 31, 1, None),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [Y623Number(coordinator, d) for d in NUMBERS] + [Y623Cooldown(coordinator)]
    )


class Y623Number(Y623Entity, NumberEntity):
    def __init__(
        self, coordinator: Y623Coordinator, description: NumberEntityDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> int | None:
        key = self.entity_description.key
        value = self.cfg.get(key)
        if key == "mic_gain" and (value is None or value < 0):
            # never set: show the gain the codec is using, if known
            value = self.coordinator.data.get("mic_gain", -1)
            return value if value >= 0 else None
        return value

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set(**{self.entity_description.key: int(value)})


class Y623Cooldown(Y623Entity, RestoreNumber):
    """Minimum time between two notifications (kept in Home Assistant)."""

    _attr_native_min_value = 0
    _attr_native_max_value = 600
    _attr_native_step = 10
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: Y623Coordinator) -> None:
        super().__init__(coordinator, "cooldown")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last and last.native_value is not None:
            self.coordinator.cooldown_s = int(last.native_value)

    @property
    def native_value(self) -> int:
        return self.coordinator.cooldown_s

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.cooldown_s = int(value)
        self.async_write_ha_state()
