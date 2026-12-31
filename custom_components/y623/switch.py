"""On/off settings stored on the camera."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity

KEYS = (
    "privacy", "surveillance", "notify", "recording", "mic", "led", "lens_correction"
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    # older firmware does not have every setting
    async_add_entities(
        Y623Switch(coordinator, key) for key in KEYS if key in coordinator.data["config"]
    )


class Y623Switch(Y623Entity, SwitchEntity):
    def __init__(self, coordinator: Y623Coordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._key = key

    @property
    def is_on(self) -> bool:
        return bool(self.cfg.get(self._key))

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set(**{self._key: 1})

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set(**{self._key: 0})
