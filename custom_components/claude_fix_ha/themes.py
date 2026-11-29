"""Bundled 'Claude Fluent' theme (Windows 11 / Fluent Design look) injected into the frontend.

No YAML editing needed: the theme is added to the frontend's theme list at runtime and re-added
after `frontend.reload_themes`.
"""

from __future__ import annotations

from typing import Any

from homeassistant.const import EVENT_THEMES_UPDATED
from homeassistant.core import Event, HomeAssistant, callback

THEME_NAME = "Claude Fluent"
_FONT = "'Segoe UI Variable Text', 'Segoe UI Variable', 'Segoe UI', system-ui, -apple-system, 'Helvetica Neue', Roboto, sans-serif"

_COMMON: dict[str, Any] = {
    "primary-font-family": _FONT,
    "paper-font-common-base_-_font-family": _FONT,
    "paper-font-body1_-_font-family": _FONT,
    "ha-font-family-body": _FONT,
    "ha-font-family-heading": "'Segoe UI Variable Display', 'Segoe UI', system-ui, -apple-system, Roboto, sans-serif",
    "ha-card-border-radius": "8px",
    "ha-card-border-width": "1px",
    "ha-dialog-border-radius": "8px",
    "ha-tile-border-radius": "8px",
    "mdc-shape-small": "4px",
    "mdc-shape-medium": "8px",
    "ha-border-radius-pill": "4px",
    "state-light-active-color": "#F7B500",
    "state-fan-active-color": "#00B7C3",
    "state-switch-active-color": "var(--primary-color)",
    "state-climate-cool-color": "#0078D4",
    "state-climate-heat-color": "#F7630C",
    # popups (dialogs, more-info, bottom sheets, menus): solid, no blur / transparency
    "dialog-backdrop-filter": "none",
    "ha-dialog-scrim-backdrop-filter": "none",
    "ha-dialog-surface-backdrop-filter": "none",
    "mdc-dialog-scrim-color": "rgba(0, 0, 0, 0.4)",
}

LIGHT: dict[str, Any] = {
    "primary-color": "#0067C0",
    "accent-color": "#0067C0",
    "primary-text-color": "#1A1A1A",
    "secondary-text-color": "#5C5C5C",
    "disabled-text-color": "#A0A0A0",
    "text-primary-color": "#FFFFFF",
    "divider-color": "rgba(0, 0, 0, 0.0803)",
    "primary-background-color": "#F3F3F3",
    "secondary-background-color": "#FAFAFA",
    "lovelace-background": "linear-gradient(135deg, #DCE6F4 0%, #F3F3F3 45%, #E9F0EC 100%) fixed",
    "card-background-color": "#FFFFFF",
    "mdc-theme-surface": "#FFFFFF",
    "ha-dialog-surface-background": "#FFFFFF",
    "ha-bottom-sheet-surface-background": "#FFFFFF",
    "ha-card-background": "rgba(255, 255, 255, 0.72)",
    "ha-card-border-color": "rgba(0, 0, 0, 0.0578)",
    "ha-card-box-shadow": "0 2px 4px rgba(0, 0, 0, 0.04)",
    "app-header-background-color": "rgba(243, 243, 243, 0.85)",
    "app-header-text-color": "#1A1A1A",
    "app-header-border-bottom": "1px solid rgba(0, 0, 0, 0.0578)",
    "sidebar-background-color": "#EEEEEE",
    "sidebar-text-color": "#1A1A1A",
    "sidebar-icon-color": "#5C5C5C",
    "sidebar-selected-background-color": "rgba(0, 0, 0, 0.0373)",
    "sidebar-selected-text-color": "#1A1A1A",
    "sidebar-selected-icon-color": "#0067C0",
    "input-fill-color": "rgba(255, 255, 255, 0.7)",
    "mdc-text-field-fill-color": "rgba(255, 255, 255, 0.7)",
    "success-color": "#0F7B0F",
    "warning-color": "#9D5D00",
    "error-color": "#C42B1C",
    "info-color": "#0067C0",
}

DARK: dict[str, Any] = {
    "primary-color": "#4CC2FF",
    "accent-color": "#4CC2FF",
    "primary-text-color": "#FFFFFF",
    "secondary-text-color": "#C5C5C5",
    "disabled-text-color": "#787878",
    "text-primary-color": "#000000",
    "divider-color": "rgba(255, 255, 255, 0.0837)",
    "primary-background-color": "#202020",
    "secondary-background-color": "#2B2B2B",
    "lovelace-background": "linear-gradient(135deg, #1B2533 0%, #202020 45%, #1E2622 100%) fixed",
    "card-background-color": "#2B2B2B",
    "mdc-theme-surface": "#2B2B2B",
    "ha-dialog-surface-background": "#2B2B2B",
    "ha-bottom-sheet-surface-background": "#2B2B2B",
    "ha-card-background": "rgba(43, 43, 43, 0.78)",
    "ha-card-border-color": "rgba(255, 255, 255, 0.0698)",
    "ha-card-box-shadow": "0 2px 4px rgba(0, 0, 0, 0.26)",
    "app-header-background-color": "rgba(32, 32, 32, 0.85)",
    "app-header-text-color": "#FFFFFF",
    "app-header-border-bottom": "1px solid rgba(255, 255, 255, 0.0698)",
    "sidebar-background-color": "#1C1C1C",
    "sidebar-text-color": "#FFFFFF",
    "sidebar-icon-color": "#C5C5C5",
    "sidebar-selected-background-color": "rgba(255, 255, 255, 0.0605)",
    "sidebar-selected-text-color": "#FFFFFF",
    "sidebar-selected-icon-color": "#4CC2FF",
    "input-fill-color": "rgba(255, 255, 255, 0.0605)",
    "mdc-text-field-fill-color": "rgba(255, 255, 255, 0.0605)",
    "success-color": "#6CCB5F",
    "warning-color": "#FCE100",
    "error-color": "#FF99A4",
    "info-color": "#4CC2FF",
}

THEME: dict[str, Any] = {**_COMMON, "modes": {"light": LIGHT, "dark": DARK}}


@callback
def async_setup_theme(hass: HomeAssistant) -> callable:
    """Inject the theme now and after every theme reload. Returns an unsubscribe callable."""
    from homeassistant.components.frontend import DATA_THEMES  # noqa: PLC0415

    def _inject() -> bool:
        themes = hass.data.get(DATA_THEMES)
        if themes is None or themes.get(THEME_NAME) == THEME:
            return False
        themes[THEME_NAME] = THEME
        return True

    if _inject():
        hass.bus.async_fire(EVENT_THEMES_UPDATED)

    @callback
    def _on_update(_event: Event) -> None:
        if _inject():  # a reload dropped our theme: add it back
            hass.bus.async_fire(EVENT_THEMES_UPDATED)

    return hass.bus.async_listen(EVENT_THEMES_UPDATED, _on_update)
