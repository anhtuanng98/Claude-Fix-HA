"""Sidebar panel registration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN, NAME, PANEL_COMPONENT, PANEL_STATIC, PANEL_URL

FRONTEND_DIR = Path(__file__).parent / "frontend"
JS_FILE = "claude-fix-ha-panel.js"


async def async_register_panel(hass: HomeAssistant, version: str) -> None:
    flag = f"{DOMAIN}_static_registered"
    if not hass.data.get(flag):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(PANEL_STATIC, str(FRONTEND_DIR), cache_headers=False)]
        )
        hass.data[flag] = True
    if PANEL_URL in hass.data.get(frontend.DATA_PANELS, {}):
        return
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title=NAME,
        sidebar_icon="mdi:robot-outline",
        module_url=f"{PANEL_STATIC}/{JS_FILE}?v={version}",
        require_admin=True,
        config={},
    )


def async_unregister_panel(hass: HomeAssistant) -> None:
    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
