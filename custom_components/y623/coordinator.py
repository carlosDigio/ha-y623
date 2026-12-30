"""Polling, pushed person events and notification rules."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Y623Api, Y623AuthError, Y623Error
from .const import (
    CONF_ADDRESS,
    CONF_HA_URL,
    CONF_WEBHOOK_ID,
    DOMAIN,
    MISSED_S,
    PHONE_POLL_S,
    PHONE_RECENT_S,
    SIGNAL_DETECTION,
    SIGNAL_KNOWN,
    SIGNAL_PERSON,
    SUBENTRY_PHONE,
    UPDATE_INTERVAL,
)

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
        # known phones: address as the camera knows it -> name
        self.phones: dict[str, str] = {
            sub.data[CONF_ADDRESS]: sub.title
            for sub in entry.get_subentries_of_type(SUBENTRY_PHONE)
        }
        self.phone_wait_s = 20
        self._phone_check: asyncio.Task[None] | None = None
        self._last_notified: datetime | None = None
        self._last_push: datetime | None = None
        self._seen_person_last: int | None = None
        self._start_pending = False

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
            # the camera forgets these if it cannot persist its settings
            wanted = {"hook": self.hook_url}
            if "phones" in data["config"]:  # firmware with known phones
                wanted["phones"] = ",".join(self.phones)
            changes = {k: v for k, v in wanted.items() if data["config"].get(k) != v}
            if changes:
                data["config"] = await self.api.set_config(**changes)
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
    def async_check_restart(self) -> None:
        """Alert about a person who appeared while Home Assistant restarted.

        Only for the first setup since the start: a reload misses nothing new.
        """
        if self.hass.data.get(f"{DOMAIN}_started_{self.config_entry.entry_id}"):
            return
        self.hass.data[f"{DOMAIN}_started_{self.config_entry.entry_id}"] = True
        last = self.data.get("last_detection") or 0
        if last and 0 <= dt_util.utcnow().timestamp() - last <= MISSED_S:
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

    def _may_notify(self) -> bool:
        """False while notifications are off, muted or too close."""
        now = dt_util.utcnow()
        config = (self.data or {}).get("config", {})
        if config.get("privacy") or not config.get("notify", 1):
            return False
        if self.silenced_until and now < self.silenced_until:
            return False
        return not self._last_notified or now - self._last_notified >= timedelta(
            seconds=self.cooldown_s
        )

    @callback
    def _send(self, signal: str, *args: Any) -> None:
        async_dispatcher_send(
            self.hass, signal.format(self.config_entry.entry_id), *args
        )

    @callback
    def async_notify_person(self) -> None:
        """Alert about a person, unless a known phone turns out to be there."""
        if self.hass.state is not CoreState.running:
            # the automations that forward the alert are not loaded yet
            if not self._start_pending:
                self._start_pending = True
                self.config_entry.async_on_unload(
                    async_at_started(self.hass, self._async_started)
                )
            return
        if not self._may_notify():
            return
        if self._phone_check and not self._phone_check.done():
            return
        self.alert_at = time.monotonic()
        if not self.phones:
            self._alert()
            return
        # take the picture now: the person may be gone when the wait ends
        self._send(SIGNAL_DETECTION)
        self._phone_check = self.config_entry.async_create_background_task(
            self.hass, self._async_check_phones(), "y623 known phones"
        )

    @callback
    def _async_started(self, _hass: HomeAssistant) -> None:
        self._start_pending = False
        self.async_notify_person()

    @callback
    def _alert(self) -> None:
        self._last_notified = dt_util.utcnow()
        self._send(SIGNAL_PERSON)

    async def _async_check_phones(self) -> None:
        """Look for a known phone for a while. Any failure ends in an alert."""
        found: list[str] = []
        try:
            found = await self._async_find_phones()
        except Exception:
            _LOGGER.exception("Known phone check failed, alerting")
        if found:
            _LOGGER.debug("Person detected, known phones here: %s", found)
            self._send(SIGNAL_KNOWN, found)
        elif self._may_notify():
            self._alert()

    async def _async_find_phones(self) -> list[str]:
        loop = self.hass.loop
        deadline = loop.time() + self.phone_wait_s
        while True:
            try:
                async with asyncio.timeout_at(max(deadline, loop.time() + 3)):
                    phones = await self.api.phones()
            except (Y623Error, TimeoutError) as err:
                _LOGGER.debug("Known phones not available: %s", err)
            else:
                if self.data:
                    self.data["phones"] = phones
                    self.async_update_listeners()
                found = [
                    self.phones[phone["address"]]
                    for phone in phones
                    if phone["address"] in self.phones
                    and 0 <= phone["age"] <= PHONE_RECENT_S
                ]
                if found:
                    return found
            left = deadline - loop.time()
            if left <= 0:
                return []
            await asyncio.sleep(min(PHONE_POLL_S, left))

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
