"""Set up the camera from the UI."""

from __future__ import annotations

from collections.abc import Mapping
from ipaddress import AddressValueError, IPv4Address
import re
from typing import Any

import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, CONF_TOKEN
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .api import Y623Api, Y623AuthError, Y623Error
from .const import (
    CONF_ADDRESS,
    CONF_HA_URL,
    CONF_WEBHOOK_ID,
    DEFAULT_PORT,
    DOMAIN,
    MAX_PHONES,
    SUBENTRY_PHONE,
)


def normalize_address(text: str) -> str | None:
    """Return a MAC as aa:bb:cc:dd:ee:ff or an IPv4 address, None if invalid."""
    text = text.strip().lower()
    if re.fullmatch(r"[0-9a-f]{2}([:-]?[0-9a-f]{2}){5}", text):
        digits = re.sub("[:-]", "", text)
        if int(digits[:2], 16) & 1:  # multicast
            return None
        return ":".join(digits[i : i + 2] for i in range(0, 12, 2))
    try:
        ip = IPv4Address(text)
    except AddressValueError:
        return None
    return None if ip.is_unspecified else str(ip)


class Y623ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address and the API token."""

    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_PHONE: PhoneFlow}

    def _update(
        self, entry: ConfigEntry, data: dict[str, Any], reason: str
    ) -> ConfigFlowResult:
        """Save the data; the update listener reloads a loaded entry."""
        changed = self.hass.config_entries.async_update_entry(entry, data=data)
        if not changed or not entry.update_listeners:
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason=reason)

    async def _probe(self, data: Mapping[str, Any]) -> tuple[dict, dict[str, str]]:
        url = data.get(CONF_HA_URL, "")
        if url and (not url.startswith("http://") or len(url) > 140):
            return {}, {CONF_HA_URL: "invalid_url"}
        api = Y623Api(
            async_get_clientsession(self.hass),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_TOKEN],
        )
        try:
            return await api.status(), {}
        except Y623AuthError:
            return {}, {"base": "invalid_auth"}
        except Y623Error:
            return {}, {"base": "cannot_connect"}

    def _default_url(self) -> str:
        try:
            url = get_url(self.hass, allow_external=False, allow_cloud=False)
        except NoURLAvailableError:
            return ""
        return url if url.startswith("http://") else ""

    def _address_schema(self, values: Mapping[str, Any]) -> dict:
        return {
            vol.Required(CONF_HOST, default=values.get(CONF_HOST, vol.UNDEFINED)): str,
            vol.Required(CONF_PORT, default=values.get(CONF_PORT, DEFAULT_PORT)): int,
            vol.Optional(
                CONF_HA_URL,
                description={
                    "suggested_value": values.get(CONF_HA_URL, self._default_url())
                },
            ): str,
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        values = user_input or {}
        if user_input is not None:
            status, errors = await self._probe(user_input)
            if not errors:
                await self.async_set_unique_id(status.get("mac") or user_input[CONF_HOST])
                self._abort_if_unique_id_configured()
                data = {**user_input, CONF_WEBHOOK_ID: webhook.async_generate_id()}
                title = data.pop(CONF_NAME)
                return self.async_create_entry(title=title, data=data)
        schema = {
            vol.Required(CONF_NAME, default=values.get(CONF_NAME, "Y623")): str,
            **self._address_schema(values),
            vol.Required(CONF_TOKEN): str,
        }
        return self.async_show_form(
            step_id="user", data_schema=vol.Schema(schema), errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, CONF_HA_URL: "", **user_input}
            _, errors = await self._probe(data)
            if not errors:
                return self._update(entry, data, "reconfigure_successful")
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(self._address_schema(user_input or entry.data)),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            _, errors = await self._probe(data)
            if not errors:
                return self._update(entry, data, "reauth_successful")
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): str}),
            errors=errors,
        )


class PhoneFlow(ConfigSubentryFlow):
    """Add or change a phone whose owner does not trigger alerts."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        entry = self._get_entry()
        coordinator = getattr(entry, "runtime_data", None)
        if coordinator and coordinator.data and "phones" not in coordinator.data["config"]:
            return self.async_abort(reason="old_firmware")
        if len(entry.get_subentries_of_type(SUBENTRY_PHONE)) >= MAX_PHONES:
            return self.async_abort(reason="too_many")
        return self._step("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return self._step("reconfigure", user_input)

    def _step(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        entry = self._get_entry()
        current = self._get_reconfigure_subentry() if step_id == "reconfigure" else None
        errors: dict[str, str] = {}
        if user_input is not None:
            address = normalize_address(user_input[CONF_ADDRESS])
            name = user_input[CONF_NAME].strip()
            if not name:
                errors[CONF_NAME] = "empty_name"
            elif not address:
                errors[CONF_ADDRESS] = "invalid_address"
            elif any(
                other.data[CONF_ADDRESS] == address
                for other in entry.get_subentries_of_type(SUBENTRY_PHONE)
                if not current or other.subentry_id != current.subentry_id
            ):
                errors[CONF_ADDRESS] = "duplicate"
            elif current:
                return self.async_update_and_abort(
                    entry, current, title=name, data={CONF_ADDRESS: address}
                )
            else:
                return self.async_create_entry(title=name, data={CONF_ADDRESS: address})
        values = user_input or (
            {CONF_NAME: current.title, **current.data} if current else {}
        )
        schema = vol.Schema(
            {vol.Required(CONF_NAME): str, vol.Required(CONF_ADDRESS): str}
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, values),
            errors=errors,
        )
