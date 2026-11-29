"""Sensors: pending errors and last analysis."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import ClaudeFixConfigEntry
from .entity import ClaudeFixEntity

SCAN_INTERVAL = timedelta(seconds=60)
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: ClaudeFixConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    analyzer = entry.runtime_data
    async_add_entities([PendingErrorsSensor(analyzer), LastAnalysisSensor(analyzer)])


class PendingErrorsSensor(ClaudeFixEntity, SensorEntity):
    """Number of distinct core errors + failed integrations right now."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:alert-circle-outline"
    _attr_should_poll = True

    def __init__(self, analyzer) -> None:
        super().__init__(analyzer, "errors")

    @property
    def native_value(self) -> int:
        return self.analyzer.pending_count()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"analyzing": self.analyzer.running}


class LastAnalysisSensor(ClaudeFixEntity, SensorEntity):
    """Timestamp of the last report, with the report as attributes."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:robot-outline"
    _attr_should_poll = False

    def __init__(self, analyzer) -> None:
        super().__init__(analyzer, "last_analysis")

    @property
    def native_value(self) -> datetime | None:
        report = self.analyzer.last_report
        if not report or not report.get("time"):
            return None
        return dt_util.parse_datetime(report["time"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        r = self.analyzer.last_report or {}
        issues = r.get("issues", [])
        return {
            "status": r.get("status"),
            "summary": r.get("summary") or r.get("error"),
            "issue_count": len(issues),
            "fixed_count": sum(1 for i in issues if i.get("status") == "fixed"),
            "issues": [
                {k: i.get(k) for k in ("title", "severity", "component", "status")} for i in issues
            ],
            "actions": r.get("actions", []),
            "mode": r.get("mode"),
            "usage": r.get("usage"),
            "analyzing": self.analyzer.running,
        }
