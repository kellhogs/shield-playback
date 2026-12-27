"""Einrichtung über die Oberfläche."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .adb import ShieldAdb, ShieldAdbError, ShieldAuthError, load_signer
from .const import CONF_RECEIVER, DEFAULT_PORT, DOMAIN


class ShieldPlaybackConfigFlow(ConfigFlow, domain=DOMAIN):
    """Fragt Adresse und Port ab und prüft die Verbindung."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> ShieldPlaybackOptionsFlow:
        """Einstellungen nach der Einrichtung."""
        return ShieldPlaybackOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Einziger Schritt."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            user_input = {**user_input, CONF_HOST: host}
            self._async_abort_entries_match({CONF_HOST: host})
            signer = await self.hass.async_add_executor_job(
                load_signer, self.hass.config.path(".storage")
            )
            adb = ShieldAdb(host, user_input[CONF_PORT], signer)
            try:
                # 45 s Zeit, um die Abfrage am Fernseher zu bestätigen
                await adb.connect(auth_timeout=45)
                await adb.read(with_foreground=True)
            except ShieldAuthError:
                errors["base"] = "not_authorized"
            except ShieldAdbError:
                errors["base"] = "cannot_connect"
            finally:
                await adb.close()
            if not errors:
                return self.async_create_entry(title="Shield Playback", data=user_input)

        suggested = user_input or {CONF_HOST: self._known_host() or ""}
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
                    int, vol.Range(min=1, max=65535)
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    def _known_host(self) -> str | None:
        """Adresse aus der Integration "Android TV Remote" vorschlagen."""
        for entry in self.hass.config_entries.async_entries("androidtv_remote"):
            if host := entry.data.get(CONF_HOST):
                return host
        return None


class ShieldPlaybackOptionsFlow(OptionsFlowWithReload):
    """AV-Receiver für den Tonmodus auswählen."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Einziger Schritt."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = vol.Schema(
            {
                vol.Optional(CONF_RECEIVER): EntitySelector(
                    EntitySelectorConfig(domain="media_player")
                )
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, self.config_entry.options
            ),
        )
