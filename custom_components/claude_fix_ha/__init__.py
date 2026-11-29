"""Claude Assistant (formerly Claude Fix HA) – read Home Assistant error logs and fix/suggest fixes with Claude."""

from __future__ import annotations

from datetime import timedelta
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import (
    CoreState,
    Event,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .analyzer import Analyzer
from .claude_client import ClaudeClient
from .const import (
    CONF_API_KEY,
    CONF_AUTO_RESTORE,
    CONF_PROFILE_DOMAINS,
    DEFAULT_AUTO_RESTORE,
    DEFAULT_PROFILE_DOMAINS,
    SERVICE_LIST_PROFILES,
    SERVICE_RESTORE_PROFILE,
    SERVICE_SAVE_PROFILES,
    CONF_MODEL,
    CONF_SCAN_INTERVAL,
    DEFAULT_MODEL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MODES,
    SERVICE_ANALYZE,
    SERVICE_CLEAR,
)
from .device_profiles import DeviceProfileManager
from .log_collector import CoreLogCapture, LogCollector, SupervisorApi
from .panel import async_register_panel, async_unregister_panel
from . import websocket as ws_api
from .themes import async_setup_theme

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BUTTON, Platform.CONVERSATION]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type ClaudeFixConfigEntry = ConfigEntry[Analyzer]

ANALYZE_SCHEMA = vol.Schema(
    {
        vol.Optional("question"): cv.string,
        vol.Optional("mode"): vol.In(MODES),
        vol.Optional("include_warnings"): cv.boolean,
    }
)


def _get_analyzer(hass: HomeAssistant) -> Analyzer:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError("Claude Assistant is not set up")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services."""

    async def handle_analyze(call: ServiceCall) -> ServiceResponse:
        analyzer = _get_analyzer(hass)
        result = await analyzer.async_analyze(
            force=True,
            question=call.data.get("question"),
            mode=call.data.get("mode"),
            include_warnings=call.data.get("include_warnings"),
        )
        return result if call.return_response else None

    async def handle_clear(call: ServiceCall) -> None:
        await _get_analyzer(hass).async_clear()

    hass.services.async_register(
        DOMAIN,
        SERVICE_ANALYZE,
        handle_analyze,
        schema=ANALYZE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, SERVICE_CLEAR, handle_clear)

    async def handle_save_profiles(call: ServiceCall) -> ServiceResponse:
        count = await _get_analyzer(hass).profiles.async_snapshot_all()
        return {"saved": count} if call.return_response else None

    async def handle_restore(call: ServiceCall) -> ServiceResponse:
        result = await _get_analyzer(hass).profiles.async_restore(
            call.data["device_id"], call.data.get("serial")
        )
        if result.get("status") != "ok":
            raise ServiceValidationError(result.get("error", "restore failed"))
        return result if call.return_response else None

    async def handle_list(call: ServiceCall) -> ServiceResponse:
        return {"profiles": _get_analyzer(hass).profiles.summary()}

    hass.services.async_register(
        DOMAIN, SERVICE_SAVE_PROFILES, handle_save_profiles, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESTORE_PROFILE,
        handle_restore,
        schema=vol.Schema({vol.Required("device_id"): cv.string, vol.Optional("serial"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_LIST_PROFILES, handle_list, supports_response=SupportsResponse.ONLY
    )
    ws_api.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ClaudeFixConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    model = entry.options.get(CONF_MODEL, entry.data.get(CONF_MODEL, DEFAULT_MODEL))
    client = ClaudeClient(session, entry.data[CONF_API_KEY], model)

    capture = CoreLogCapture()
    root = logging.getLogger()
    root.addHandler(capture)
    entry.async_on_unload(lambda: root.removeHandler(capture))

    collector = LogCollector(hass, capture, SupervisorApi(session))
    analyzer = Analyzer(hass, entry, client, collector)
    await analyzer.async_load()
    entry.runtime_data = analyzer

    domains = entry.options.get(CONF_PROFILE_DOMAINS, DEFAULT_PROFILE_DOMAINS)
    profiles = DeviceProfileManager(
        hass,
        [d.strip() for d in str(domains).split(",") if d.strip()],
        entry.options.get(CONF_AUTO_RESTORE, DEFAULT_AUTO_RESTORE),
        ai_matcher=analyzer.async_match_entities,
    )
    analyzer.profiles = profiles
    await profiles.async_setup()
    entry.async_on_unload(profiles.async_unload)

    integration = await async_get_integration(hass, DOMAIN)
    await async_register_panel(hass, str(integration.version))
    entry.async_on_unload(async_setup_theme(hass))

    interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    if interval > 0:

        async def _scheduled(_now=None) -> None:
            await analyzer.async_analyze(force=False)

        entry.async_on_unload(
            async_track_time_interval(hass, _scheduled, timedelta(minutes=interval))
        )

        # first scan a few minutes after HA has fully started (startup is noisy)
        def _schedule_first(_event: Event | None = None) -> None:
            entry.async_on_unload(async_call_later(hass, 300, _scheduled))

        if hass.state is CoreState.running:
            _schedule_first()
        else:
            entry.async_on_unload(
                hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _schedule_first)
            )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ClaudeFixConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_entry(hass: HomeAssistant, entry: ClaudeFixConfigEntry) -> None:
    async_unregister_panel(hass)


async def async_unload_entry(hass: HomeAssistant, entry: ClaudeFixConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
