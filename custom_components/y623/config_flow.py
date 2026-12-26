"""Set up the camera from the UI."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .api import Y623Api, Y623AuthError, Y623Error
from .const import CONF_HA_URL, CONF_WEBHOOK_ID, DEFAULT_PORT, DOMAIN


class Y623ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address and the API token."""

    VERSION = 1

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
            vol.Required(CONF_HOST, default=values.get(CONF_HOST, "10.5.5.3")): str,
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
            vol.Required(CONF_NAME, default=values.get(CONF_NAME, "Garaje")): str,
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
                return self.async_update_reload_and_abort(entry, data=data)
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
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): str}),
            errors=errors,
        )
