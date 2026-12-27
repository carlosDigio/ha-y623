"""Polling, pushed person events and notification rules."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Y623Api, Y623AuthError, Y623Error
from .const import CONF_HA_URL, CONF_WEBHOOK_ID, DOMAIN, SIGNAL_PERSON, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type Y623ConfigEntry = ConfigEntry[Y623Coordinator]


class Y623Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    """One compact status request per minute; detections are pushed."""

    config_entry: Y623ConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: Y623ConfigEntry, api: Y623Api
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.api = api
        self.latency_ms: int | None = None
        self.last_success: datetime = dt_util.utcnow()
        self.pushed_person = False
        self.cooldown_s = 60
        self.silenced_until: datetime | None = None
        # monotonic time of the last alert: older cached stills are stale
        self.alert_at = 0.0
        self._last_notified: datetime | None = None
        self._last_push: datetime | None = None
        self._seen_person_last: int | None = None

    @property
    def hook_url(self) -> str:
        """URL the camera fetches when a person appears or leaves."""
        base = self.config_entry.data.get(CONF_HA_URL, "").rstrip("/")
        if not base:
            return ""
        return f"{base}/api/webhook/{self.config_entry.data[CONF_WEBHOOK_ID]}"

    async def _async_update_data(self) -> dict[str, Any]:
        start = time.monotonic()
        try:
            data = await self.api.status()
            self.latency_ms = round((time.monotonic() - start) * 1000)
            # the camera forgets the hook if it cannot persist its settings
            if data["config"].get("hook") != self.hook_url:
                data["config"] = await self.api.set_config(hook=self.hook_url)
        except Y623AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Y623Error as err:
            raise UpdateFailed(str(err)) from err
        self.last_success = dt_util.utcnow()
        self._check_missed_person(data)
        return data

    def _check_missed_person(self, data: dict[str, Any]) -> None:
        """Fallback when a push did not arrive: the camera's last detection."""
        last = data.get("last_detection") or 0
        previous, self._seen_person_last = self._seen_person_last, last
        self.pushed_person = bool(data.get("person"))
        if previous is None or not last or last == previous:
            return
        if (
            self._last_push is None
            or dt_util.utcnow() - self._last_push > timedelta(seconds=90)
        ):
            self.async_notify_person()

    @callback
    def async_push(self, present: bool) -> None:
        """Handle the camera's webhook call."""
        self.pushed_person = present
        if present:
            self._last_push = dt_util.utcnow()
        if self.data:
            self.data["person"] = int(present)
        self.async_update_listeners()
        if present:
            self.async_notify_person()

    @callback
    def async_notify_person(self) -> None:
        """Fire the event entity unless notifications are off, muted or too close."""
        now = dt_util.utcnow()
        config = (self.data or {}).get("config", {})
        if config.get("privacy") or not config.get("notify", 1):
            return
        if self.silenced_until and now < self.silenced_until:
            return
        if self._last_notified and now - self._last_notified < timedelta(
            seconds=self.cooldown_s
        ):
            return
        self._last_notified = now
        self.alert_at = time.monotonic()
        async_dispatcher_send(
            self.hass, SIGNAL_PERSON.format(self.config_entry.entry_id)
        )

    @callback
    def async_silence(self, minutes: int) -> None:
        self.silenced_until = dt_util.utcnow() + timedelta(minutes=minutes)
        self.async_update_listeners()

    async def async_set(self, **settings: Any) -> None:
        """Change camera settings and reflect them at once."""
        try:
            config = await self.api.set_config(**settings)
        except Y623Error as err:
            raise HomeAssistantError(f"La cámara no aceptó el cambio: {err}") from err
        self.async_set_updated_data({**self.data, "config": config})
