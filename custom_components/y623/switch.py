"""On/off settings stored on the camera."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity

KEYS = ("privacy", "surveillance", "notify", "recording", "mic", "led")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(Y623Switch(entry.runtime_data, key) for key in KEYS)


class Y623Switch(Y623Entity, SwitchEntity):
    def __init__(self, coordinator: Y623Coordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._key = key

    @property
    def is_on(self) -> bool:
        return bool(self.cfg[self._key])

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set(**{self._key: 1})

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set(**{self._key: 0})
