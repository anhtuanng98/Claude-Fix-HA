"""Toolset permission / rollback tests."""

from pathlib import Path

from homeassistant.core import HomeAssistant

from custom_components.claude_fix_ha.fixer import Toolset
from custom_components.claude_fix_ha.log_collector import CoreLogCapture, LogCollector, SupervisorApi
from homeassistant.helpers.aiohttp_client import async_get_clientsession


async def test_toolset(hass: HomeAssistant) -> None:
    cfg = Path(hass.config.config_dir)
    (cfg / "configuration.yaml").write_text("default_config:\n")
    (cfg / "secrets.yaml").write_text("pw: x\n")
    collector = LogCollector(hass, CoreLogCapture(), SupervisorApi(async_get_clientsession(hass)))

    safe = Toolset(hass, collector, "suggest", True)
    names = {t["name"] for t in safe.definitions()}
    assert "write_config_file" not in names and "reload_config_entry" not in names
    assert "not available" in await safe.execute("write_config_file", {"path": "a.yaml", "content": "", "reason": ""})
    assert "outside" in await safe.execute("read_config_file", {"path": "../etc/passwd"})
    assert "private" in await safe.execute("read_config_file", {"path": ".storage/auth"})
    assert "default_config" in await safe.execute("read_config_file", {"path": "configuration.yaml"})

    full = Toolset(hass, collector, "auto_full", True)
    # broken YAML -> rolled back
    out = await full.execute(
        "write_config_file", {"path": "configuration.yaml", "content": "default_config:\n  bad: [", "reason": "t"}
    )
    assert "rolled back" in out, out
    assert (cfg / "configuration.yaml").read_text() == "default_config:\n"
    out = await full.execute(
        "write_config_file", {"path": "configuration.yaml", "content": "homeassistant:\n  name: Test\n", "reason": "t"}
    )
    assert "passed" in out, out
    assert list((cfg / "claude_fix_ha" / "backups").iterdir())
    assert full.actions
