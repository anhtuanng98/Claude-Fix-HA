"""Button: analyse now."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ClaudeFixConfigEntry
from .entity import ClaudeFixEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: ClaudeFixConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([AnalyzeButton(entry.runtime_data)])


class AnalyzeButton(ClaudeFixEntity, ButtonEntity):
    _attr_icon = "mdi:auto-fix"

    def __init__(self, analyzer) -> None:
        super().__init__(analyzer, "analyze")

    async def async_press(self) -> None:
        # run in background so the UI does not wait for Claude
        self.hass.async_create_task(self.analyzer.async_analyze(force=True))
