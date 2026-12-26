"""Restart and silence buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Y623Error
from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity

KEYS = ("reboot", "restart_video", "silence_15", "silence_60")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(Y623Button(entry.runtime_data, key) for key in KEYS)


class Y623Button(Y623Entity, ButtonEntity):
    def __init__(self, coordinator: Y623Coordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._key = key
        if key == "reboot":
            self._attr_device_class = ButtonDeviceClass.RESTART

    async def async_press(self) -> None:
        try:
            if self._key == "reboot":
                await self.coordinator.api.reboot()
            elif self._key == "restart_video":
                await self.coordinator.api.restart_video()
            else:
                self.coordinator.async_silence(int(self._key.rsplit("_", 1)[1]))
        except Y623Error as err:
            raise HomeAssistantError(f"La cámara no respondió: {err}") from err
