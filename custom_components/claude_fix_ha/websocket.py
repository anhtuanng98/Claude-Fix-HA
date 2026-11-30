"""WebSocket API used by the sidebar panel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .claude_client import ClaudeApiError, ClaudeAuthError, ClaudeClient
from .device_profiles import all_devices
from .const import (
    CONF_API_KEY,
    CONF_AUTO_RESTORE,
    CONF_CAMERAS,
    CONF_INCLUDE_ADDONS,
    CONF_INCLUDE_HOST,
    CONF_INCLUDE_WARNINGS,
    CONF_LANGUAGE,
    CONF_MAX_TURNS,
    CONF_MODE,
    CONF_MODEL,
    CONF_NOTIFY,
    CONF_PROFILE_DOMAINS,
    CONF_REDACT,
    CONF_SCAN_INTERVAL,
    DEFAULT_AUTO_RESTORE,
    DEFAULT_INCLUDE_ADDONS,
    DEFAULT_INCLUDE_HOST,
    DEFAULT_INCLUDE_WARNINGS,
    DEFAULT_LANGUAGE,
    DEFAULT_MAX_TURNS,
    DEFAULT_MODE,
    DEFAULT_MODEL,
    DEFAULT_NOTIFY,
    DEFAULT_PROFILE_DOMAINS,
    DEFAULT_REDACT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LANGUAGES,
    MODELS,
    MODES,
)

SETTINGS_DEFAULTS: dict[str, Any] = {
    CONF_MODEL: DEFAULT_MODEL,
    CONF_MODE: DEFAULT_MODE,
    CONF_LANGUAGE: DEFAULT_LANGUAGE,
    CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    CONF_INCLUDE_WARNINGS: DEFAULT_INCLUDE_WARNINGS,
    CONF_INCLUDE_ADDONS: DEFAULT_INCLUDE_ADDONS,
    CONF_INCLUDE_HOST: DEFAULT_INCLUDE_HOST,
    CONF_REDACT: DEFAULT_REDACT,
    CONF_NOTIFY: DEFAULT_NOTIFY,
    CONF_MAX_TURNS: DEFAULT_MAX_TURNS,
    CONF_CAMERAS: "",
    CONF_PROFILE_DOMAINS: DEFAULT_PROFILE_DOMAINS,
    CONF_AUTO_RESTORE: DEFAULT_AUTO_RESTORE,
}

SETTINGS_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_API_KEY): str,
        vol.Optional(CONF_MODEL): vol.All(str, vol.Length(min=3)),
        vol.Optional(CONF_MODE): vol.In(MODES),
        vol.Optional(CONF_LANGUAGE): vol.In(list(LANGUAGES)),
        vol.Optional(CONF_SCAN_INTERVAL): vol.All(vol.Coerce(int), vol.Range(min=0, max=1440)),
        vol.Optional(CONF_INCLUDE_WARNINGS): bool,
        vol.Optional(CONF_INCLUDE_ADDONS): bool,
        vol.Optional(CONF_INCLUDE_HOST): bool,
        vol.Optional(CONF_REDACT): bool,
        vol.Optional(CONF_NOTIFY): bool,
        vol.Optional(CONF_MAX_TURNS): vol.All(vol.Coerce(int), vol.Range(min=1, max=30)),
        vol.Optional(CONF_CAMERAS): str,
        vol.Optional(CONF_PROFILE_DOMAINS): str,
        vol.Optional(CONF_AUTO_RESTORE): bool,
    }
)


def _entry(hass: HomeAssistant):
    for entry in hass.config_entries.async_entries(DOMAIN):
        return entry
    return None


def current_settings(entry) -> dict[str, Any]:
    out = {k: entry.options.get(k, entry.data.get(k, v)) for k, v in SETTINGS_DEFAULTS.items()}
    key = entry.data.get(CONF_API_KEY, "")
    out["api_key_hint"] = f"…{key[-4:]}" if len(key) > 8 else ("set" if key else "")
    return out


@callback
def async_register(hass: HomeAssistant) -> None:
    for handler in (ws_info, ws_save_settings, ws_analyze, ws_clear, ws_profiles_save, ws_profile_restore, ws_profile_delete):
        websocket_api.async_register_command(hass, handler)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/info"})
@websocket_api.require_admin
@callback
def ws_info(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entry = _entry(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_setup", "Claude Assistant is not set up")
        return
    loaded = entry.state is ConfigEntryState.LOADED
    analyzer = entry.runtime_data if loaded else None
    language = current_settings(entry)[CONF_LANGUAGE]
    report = analyzer.last_report if analyzer else None
    devices = []
    for d in all_devices(dr.async_get(hass)):
        if d.serial_number:
            devices.append(
                {
                    "id": d.id,
                    "name": d.name_by_user or d.name,
                    "serial": d.serial_number,
                    "manufacturer": d.manufacturer,
                    "model": d.model,
                }
            )
    devices.sort(key=lambda d: (d["name"] or "").lower())
    connection.send_result(
        msg["id"],
        {
            "loaded": loaded,
            "state": entry.state.value,
            "settings": current_settings(entry),
            "models": MODELS,
            "modes": MODES,
            "languages": LANGUAGES,
            "running": bool(analyzer and analyzer.running),
            "pending": analyzer.pending_count() if analyzer else None,
            "report": report,
            "report_markdown": analyzer.render_markdown(report, language)
            if analyzer and report and report.get("status") == "ok"
            else None,
            "history": analyzer.history if analyzer else [],
            "profiles": analyzer.profiles.summary() if analyzer and analyzer.profiles else [],
            "restore_results": analyzer.profiles.last_results if analyzer and analyzer.profiles else [],
            "devices": devices,
            "agent_id": er.async_get(hass).async_get_entity_id(
                "conversation", DOMAIN, f"{entry.entry_id}_assistant"
            ),
        },
    )


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/save_settings", vol.Required("settings"): dict}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save_settings(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entry = _entry(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_setup", "Claude Assistant is not set up")
        return
    try:
        new = SETTINGS_SCHEMA(msg["settings"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    data = dict(entry.data)
    api_key = (new.pop(CONF_API_KEY, "") or "").strip()
    options = {**current_settings(entry), **new}
    options.pop("api_key_hint", None)
    warning = None
    if api_key or new.get(CONF_MODEL):
        client = ClaudeClient(async_get_clientsession(hass), api_key or data[CONF_API_KEY], options[CONF_MODEL])
        try:
            await client.validate()
        except ClaudeAuthError:
            connection.send_error(msg["id"], "invalid_auth", "API key không đúng / invalid API key")
            return
        except ClaudeApiError as err:
            # Network problem, rate limit or empty credit balance: the key itself may be fine, and
            # the user must still be able to change model / interval to stop spending.
            warning = str(err)[:300]
    if api_key:
        data[CONF_API_KEY] = api_key
    # the entry update listener reloads the integration with the new settings
    hass.config_entries.async_update_entry(entry, data=data, options=options)
    connection.send_result(msg["id"], {"ok": True, "warning": warning})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/analyze",
        vol.Optional("question"): str,
        vol.Optional("mode"): vol.In(MODES),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_analyze(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entry = _entry(hass)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_loaded", "Integration is not loaded")
        return
    result = await entry.runtime_data.async_analyze(
        force=True, question=msg.get("question") or None, mode=msg.get("mode")
    )
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/clear_history"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_clear(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entry = _entry(hass)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_loaded", "Integration is not loaded")
        return
    await entry.runtime_data.async_clear()
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/profiles/save"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_profiles_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entry = _entry(hass)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_loaded", "Integration is not loaded")
        return
    count = await entry.runtime_data.profiles.async_snapshot_all()
    connection.send_result(msg["id"], {"saved": count})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/profiles/restore",
        vol.Required("device_id"): str,
        vol.Optional("serial"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_profile_restore(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entry = _entry(hass)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_loaded", "Integration is not loaded")
        return
    result = await entry.runtime_data.profiles.async_restore(msg["device_id"], msg.get("serial"))
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/profiles/delete", vol.Required("serial"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_profile_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entry = _entry(hass)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_loaded", "Integration is not loaded")
        return
    removed = await entry.runtime_data.profiles.async_delete(msg["serial"])
    connection.send_result(msg["id"], {"removed": removed})
