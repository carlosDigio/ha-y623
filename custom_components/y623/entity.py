"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import Y623Coordinator


class Y623Entity(CoordinatorEntity[Y623Coordinator]):
    """Common device information and naming."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: Y623Coordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        data = coordinator.data or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            connections=(
                {(CONNECTION_NETWORK_MAC, data["mac"])} if data.get("mac") else set()
            ),
            name=entry.title,
            manufacturer="YI",
            model="Home 2K Pro (Y623)",
            sw_version=data.get("firmware"),
        )

    @property
    def cfg(self) -> dict:
        """Current camera settings."""
        return self.coordinator.data["config"]
