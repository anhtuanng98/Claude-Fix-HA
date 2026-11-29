"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .analyzer import Analyzer
from .const import DOMAIN, NAME, SIGNAL_UPDATE


class ClaudeFixEntity(Entity):
    _attr_has_entity_name = True

    def __init__(self, analyzer: Analyzer, key: str) -> None:
        self.analyzer = analyzer
        self._attr_translation_key = key
        self._attr_unique_id = f"{analyzer.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, analyzer.entry.entry_id)},
            name=NAME,
            manufacturer="Anthropic Claude",
            model=analyzer.client.model,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self.async_write_ha_state)
        )
