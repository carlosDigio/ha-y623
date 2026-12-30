"""Cámara Y623: local control of the YI Home 2K Pro running y623-mainline."""

from __future__ import annotations

from aiohttp import web

from homeassistant.components import webhook
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import Y623Api
from .const import CONF_WEBHOOK_ID, DOMAIN
from .coordinator import Y623ConfigEntry, Y623Coordinator
from .media_source import RecordingView

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.EVENT,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def _async_reload(hass: HomeAssistant, entry: Y623ConfigEntry) -> None:
    """A phone was added, changed or removed, or the connection changed."""
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.http.register_view(RecordingView(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Y623ConfigEntry) -> bool:
    api = Y623Api(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        entry.data[CONF_TOKEN],
    )
    # before the phone list is read, so a change during the setup is not lost
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    coordinator = Y623Coordinator(hass, entry, api)

    async def handle_webhook(
        hass: HomeAssistant, webhook_id: str, request: web.Request
    ) -> None:
        state = request.query.get("state")
        if state in ("0", "1"):
            coordinator.async_push(state == "1")

    webhook_id = entry.data[CONF_WEBHOOK_ID]
    webhook.async_register(
        hass,
        DOMAIN,
        entry.title,
        webhook_id,
        handle_webhook,
        local_only=True,
        allowed_methods=["GET"],
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))

    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_check_restart()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Y623ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
