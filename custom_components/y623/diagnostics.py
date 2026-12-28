"""Diagnostics without secrets."""

from __future__ import annotations

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import Y623ConfigEntry

REDACT = {"token", "webhook_id", "hook", "ha_url", "host", "ip", "vpn_ip", "mac",
          "phones"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: Y623ConfigEntry
) -> dict:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "status": async_redact_data(coordinator.data, REDACT),
        "latency_ms": coordinator.latency_ms,
    }
