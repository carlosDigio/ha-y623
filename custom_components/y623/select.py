"""Operating mode and multiple-choice settings."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity

CHOICES = {
    "night": ["auto", "day", "night"],
    "rec_mode": ["continuous", "event"],
    "quality": ["high", "medium", "low"],
}
MODES = {
    "privacy": {"privacy": 1},
    "normal": {"privacy": 0, "surveillance": 0},
    "surveillance": {"privacy": 0, "surveillance": 1, "notify": 1},
    "silent": {"privacy": 0, "surveillance": 1, "notify": 0},
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [Y623Mode(coordinator)]
        + [Y623Select(coordinator, key) for key in CHOICES]
    )


class Y623Mode(Y623Entity, SelectEntity):
    """Privacy, normal, surveillance or silent surveillance."""

    _attr_options = list(MODES)

    def __init__(self, coordinator: Y623Coordinator) -> None:
        super().__init__(coordinator, "mode")

    @property
    def current_option(self) -> str:
        if self.cfg["privacy"]:
            return "privacy"
        if not self.cfg["surveillance"]:
            return "normal"
        return "surveillance" if self.cfg["notify"] else "silent"

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set(**MODES[option])


class Y623Select(Y623Entity, SelectEntity):
    def __init__(self, coordinator: Y623Coordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._key = key
        self._attr_options = CHOICES[key]

    @property
    def current_option(self) -> str:
        return self.cfg[self._key]

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set(**{self._key: option})
