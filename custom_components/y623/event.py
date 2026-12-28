"""Person event, already filtered by the notification settings."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SIGNAL_KNOWN, SIGNAL_PERSON
from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [Y623PersonEvent(entry.runtime_data), Y623KnownEvent(entry.runtime_data)]
    )


class Y623PersonEvent(Y623Entity, EventEntity):
    _attr_event_types = ["person"]

    def __init__(self, coordinator: Y623Coordinator) -> None:
        super().__init__(coordinator, "person_alert")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        @callback
        def fire() -> None:
            self._trigger_event("person")
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_PERSON.format(self.coordinator.config_entry.entry_id),
                fire,
            )
        )


class Y623KnownEvent(Y623Entity, EventEntity):
    """A person was seen while a known phone was there: no alert was sent."""

    _attr_event_types = ["known"]

    def __init__(self, coordinator: Y623Coordinator) -> None:
        super().__init__(coordinator, "known_person")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        @callback
        def fire(phones: list[str]) -> None:
            self._trigger_event("known", {"phones": phones})
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_KNOWN.format(self.coordinator.config_entry.entry_id),
                fire,
            )
        )
