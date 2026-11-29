"""Config flow for Claude Assistant."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .claude_client import ClaudeApiError, ClaudeAuthError, ClaudeClient
from .const import (
    CONF_AUTO_RESTORE,
    CONF_PROFILE_DOMAINS,
    DEFAULT_AUTO_RESTORE,
    DEFAULT_PROFILE_DOMAINS,
    CONF_CAMERAS,
    CONF_API_KEY,
    CONF_INCLUDE_ADDONS,
    CONF_INCLUDE_HOST,
    CONF_INCLUDE_WARNINGS,
    CONF_LANGUAGE,
    CONF_MAX_TURNS,
    CONF_MODE,
    CONF_MODEL,
    CONF_NOTIFY,
    CONF_REDACT,
    CONF_SCAN_INTERVAL,
    DEFAULT_INCLUDE_ADDONS,
    DEFAULT_INCLUDE_HOST,
    DEFAULT_INCLUDE_WARNINGS,
    DEFAULT_LANGUAGE,
    DEFAULT_MAX_TURNS,
    DEFAULT_MODE,
    DEFAULT_MODEL,
    DEFAULT_NOTIFY,
    DEFAULT_REDACT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LANGUAGES,
    MODELS,
    MODES,
    NAME,
)

KEYS_URL = "https://console.anthropic.com/settings/keys"


def _model_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=MODELS, custom_value=True, mode=SelectSelectorMode.DROPDOWN)
    )


def _mode_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=MODES, translation_key="mode", mode=SelectSelectorMode.LIST)
    )


def _language_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=k, label=v) for k, v in LANGUAGES.items()],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


async def _validate(hass, api_key: str, model: str) -> str | None:
    client = ClaudeClient(async_get_clientsession(hass), api_key, model)
    try:
        await client.validate()
    except ClaudeAuthError:
        return "invalid_auth"
    except ClaudeApiError:
        return "cannot_connect"
    return None


class ClaudeFixConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_API_KEY] = user_input[CONF_API_KEY].strip()
            error = await _validate(self.hass, user_input[CONF_API_KEY], user_input[CONF_MODEL])
            if error:
                errors["base"] = error
            else:
                return self.async_create_entry(
                    title=NAME,
                    data={CONF_API_KEY: user_input[CONF_API_KEY]},
                    options={
                        CONF_MODEL: user_input[CONF_MODEL],
                        CONF_MODE: user_input[CONF_MODE],
                        CONF_LANGUAGE: user_input[CONF_LANGUAGE],
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Required(CONF_MODEL, default=DEFAULT_MODEL): _model_selector(),
                vol.Required(CONF_MODE, default=DEFAULT_MODE): _mode_selector(),
                vol.Required(CONF_LANGUAGE, default=DEFAULT_LANGUAGE): _language_selector(),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
            description_placeholders={"keys_url": KEYS_URL},
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            error = await _validate(self.hass, key, entry.options.get(CONF_MODEL, DEFAULT_MODEL))
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(entry, data={CONF_API_KEY: key})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {vol.Required(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ClaudeFixOptionsFlow()


class ClaudeFixOptionsFlow(OptionsFlow):
    """Options: model, mode, schedule, sources, privacy."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input.setdefault(CONF_CAMERAS, "")
            user_input.setdefault(CONF_PROFILE_DOMAINS, "")
            return self.async_create_entry(data=user_input)

        o = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(CONF_MODEL, default=o.get(CONF_MODEL, DEFAULT_MODEL)): _model_selector(),
                vol.Required(CONF_MODE, default=o.get(CONF_MODE, DEFAULT_MODE)): _mode_selector(),
                vol.Required(CONF_LANGUAGE, default=o.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)): _language_selector(),
                vol.Required(
                    CONF_SCAN_INTERVAL, default=o.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): NumberSelector(
                    NumberSelectorConfig(min=0, max=1440, step=5, unit_of_measurement="min", mode=NumberSelectorMode.BOX)
                ),
                vol.Required(
                    CONF_INCLUDE_WARNINGS, default=o.get(CONF_INCLUDE_WARNINGS, DEFAULT_INCLUDE_WARNINGS)
                ): BooleanSelector(),
                vol.Required(
                    CONF_INCLUDE_ADDONS, default=o.get(CONF_INCLUDE_ADDONS, DEFAULT_INCLUDE_ADDONS)
                ): BooleanSelector(),
                vol.Required(
                    CONF_INCLUDE_HOST, default=o.get(CONF_INCLUDE_HOST, DEFAULT_INCLUDE_HOST)
                ): BooleanSelector(),
                vol.Required(CONF_REDACT, default=o.get(CONF_REDACT, DEFAULT_REDACT)): BooleanSelector(),
                vol.Required(CONF_NOTIFY, default=o.get(CONF_NOTIFY, DEFAULT_NOTIFY)): BooleanSelector(),
                vol.Optional(
                    CONF_CAMERAS, description={"suggested_value": o.get(CONF_CAMERAS, "")}
                ): TextSelector(TextSelectorConfig(multiline=True)),
                vol.Optional(
                    CONF_PROFILE_DOMAINS,
                    description={"suggested_value": o.get(CONF_PROFILE_DOMAINS, DEFAULT_PROFILE_DOMAINS)},
                ): TextSelector(),
                vol.Required(
                    CONF_AUTO_RESTORE, default=o.get(CONF_AUTO_RESTORE, DEFAULT_AUTO_RESTORE)
                ): BooleanSelector(),
                vol.Required(CONF_MAX_TURNS, default=o.get(CONF_MAX_TURNS, DEFAULT_MAX_TURNS)): NumberSelector(
                    NumberSelectorConfig(min=1, max=30, step=1, mode=NumberSelectorMode.BOX)
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
