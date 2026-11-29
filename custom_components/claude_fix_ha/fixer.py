"""Tools Claude may call: read-only diagnostics and (optionally) fix actions."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import shutil
import time
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import ADDON_LOG_LINES, DOMAIN, MAX_TOOL_OUTPUT, MODE_AUTO_FULL, MODE_AUTO_SAFE
from .camera import CameraConfig, DahuaCamera
from .log_collector import LogCollector
from .scrypted import SCRYPTED_LOG_LINES, is_scrypted
from .util import redact, truncate

_LOGGER = logging.getLogger(__name__)

DENIED_NAMES = {"secrets.yaml", "known_devices.yaml", "ip_bans.yaml"}
DENIED_DIRS = {".storage", ".cloud", "deps", "tts", "backups", ".git"}
DENIED_SUFFIXES = {".db", ".db-wal", ".db-shm", ".sqlite", ".pem", ".key", ".crt", ".zip", ".tar"}
WRITABLE_SUFFIXES = {".yaml", ".yml"}
MAX_READ = 60_000

RELOADABLE = [
    "all",
    "core_config",
    "automation",
    "script",
    "scene",
    "template",
    "group",
    "input_boolean",
    "input_number",
    "input_select",
    "input_text",
    "input_datetime",
    "input_button",
    "timer",
    "counter",
    "schedule",
    "zone",
    "person",
    "rest",
    "command_line",
    "mqtt",
]

REPORT_TOOL: dict[str, Any] = {
    "name": "submit_report",
    "description": (
        "Submit the final diagnosis. Call exactly once, at the very end, after any "
        "investigation and fixes. Every distinct problem gets one item."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {
                "type": "string",
                "description": "2-4 sentence overview of system health.",
            },
            "issues": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "severity": {"type": "string", "enum": ["critical", "error", "warning", "info"]},
                        "component": {
                            "type": "string",
                            "description": "e.g. 'integration: mqtt', 'add-on: core_mosquitto', 'supervisor', 'host', 'core'",
                        },
                        "cause": {"type": "string", "description": "Most likely root cause."},
                        "fix_steps": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Concrete steps the user can follow (UI paths, YAML snippets).",
                        },
                        "status": {
                            "type": "string",
                            "enum": ["fixed", "partially_fixed", "needs_user", "ignored"],
                        },
                        "actions_taken": {"type": "array", "items": {"type": "string"}},
                        "error_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "ids of the core log entries this issue covers",
                        },
                    },
                    "required": ["title", "severity", "component", "cause", "fix_steps", "status"],
                },
            },
        },
        "required": ["summary", "issues"],
    },
}


class Toolset:
    """Executes Claude's tool calls with mode-based permissions."""

    def __init__(
        self,
        hass: HomeAssistant,
        collector: LogCollector,
        mode: str,
        redact_enabled: bool,
        cameras: list[CameraConfig] | None = None,
        scrypted_slug: str | None = None,
    ) -> None:
        self.hass = hass
        self.cameras = {c.name.lower(): c for c in cameras or []}
        self.scrypted_slug = scrypted_slug
        self.collector = collector
        self.mode = mode
        self.redact_enabled = redact_enabled
        self.actions: list[str] = []
        self.restart_requested: str | None = None
        self.config_dir = Path(hass.config.config_dir).resolve()

    # ------------------------------------------------------------------ schemas
    def definitions(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = [
            {
                "name": "get_core_log_entry",
                "description": "Full message and traceback for one core log entry by its id.",
                "input_schema": {
                    "type": "object",
                    "properties": {"id": {"type": "string"}},
                    "required": ["id"],
                },
            },
            {
                "name": "list_config_dir",
                "description": "List files in a directory under the Home Assistant config folder.",
                "input_schema": {
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "relative, '' = root"}},
                    "required": ["path"],
                },
            },
            {
                "name": "read_config_file",
                "description": (
                    "Read a text file under the config folder (e.g. configuration.yaml, "
                    "automations.yaml, packages/x.yaml, custom_components/x/manifest.json). "
                    "secrets.yaml and .storage are never readable."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            },
            {
                "name": "get_config_entries",
                "description": "List config entries (integrations) for a domain with their state and error reason.",
                "input_schema": {
                    "type": "object",
                    "properties": {"domain": {"type": "string"}},
                    "required": ["domain"],
                },
            },
            {
                "name": "get_entity_states",
                "description": "Current state + attributes of entities whose entity_id starts with a prefix (max 30).",
                "input_schema": {
                    "type": "object",
                    "properties": {"prefix": {"type": "string", "description": "e.g. 'sensor.zigbee'"}},
                    "required": ["prefix"],
                },
            },
        ]
        if self.collector.supervisor.available:
            tools += [
                {
                    "name": "get_addon_logs",
                    "description": "Raw recent logs of one add-on (not filtered).",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "slug": {"type": "string"},
                            "lines": {"type": "integer", "minimum": 20, "maximum": 500},
                        },
                        "required": ["slug"],
                    },
                },
                {
                    "name": "get_addon_info",
                    "description": "Add-on details: state, version, options (secrets redacted), boot, watchdog.",
                    "input_schema": {
                        "type": "object",
                        "properties": {"slug": {"type": "string"}},
                        "required": ["slug"],
                    },
                },
            ]
        if self.collector.supervisor.available:
            tools.append(
                {
                    "name": "get_scrypted_logs",
                    "description": (
                        "Raw Scrypted add-on log (includes HomeKit / Rebroadcast / camera plugin console "
                        "lines). Optional case-insensitive 'grep' text filter."
                    ),
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "lines": {"type": "integer", "minimum": 50, "maximum": 3000},
                            "grep": {"type": "string"},
                        },
                    },
                }
            )
        if self.cameras:
            tools += [
                {
                    "name": "list_cameras",
                    "description": "Imou/Dahua cameras the user configured (name, IP, RTSP URLs).",
                    "input_schema": {"type": "object", "properties": {}},
                },
                {
                    "name": "camera_get_encode",
                    "description": (
                        "Read the video encoder settings (codec, fps, GOP, bitrate, profile, resolution, "
                        "smart codec) of a configured Imou/Dahua camera, main and sub streams."
                    ),
                    "input_schema": {
                        "type": "object",
                        "properties": {"camera": {"type": "string", "description": "camera name"}},
                        "required": ["camera"],
                    },
                },
            ]
        if self.mode in (MODE_AUTO_SAFE, MODE_AUTO_FULL) and self.cameras:
            tools.append(
                {
                    "name": "camera_set_encode",
                    "description": (
                        "Change encoder settings of a configured Imou/Dahua camera stream. Typical HomeKit fix: "
                        "compression H.264, fps 15, gop 60 (=4 s), bitrate_control VBR, profile High, "
                        "disable_smart_codec true. Read the current values first and only send the fields "
                        "you change. The stream restarts for a few seconds."
                    ),
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "camera": {"type": "string"},
                            "stream": {"type": "string", "enum": ["main", "sub", "sub2"]},
                            "compression": {"type": "string", "enum": ["H.264", "H.265"]},
                            "fps": {"type": "integer", "minimum": 5, "maximum": 30},
                            "gop": {"type": "integer", "minimum": 10, "maximum": 200},
                            "bitrate_kbps": {"type": "integer", "minimum": 256, "maximum": 8192},
                            "bitrate_control": {"type": "string", "enum": ["CBR", "VBR"]},
                            "profile": {"type": "string", "enum": ["Baseline", "Main", "High"]},
                            "width": {"type": "integer"},
                            "height": {"type": "integer"},
                            "disable_smart_codec": {"type": "boolean"},
                        },
                        "required": ["camera", "stream"],
                    },
                }
            )
        if self.mode in (MODE_AUTO_SAFE, MODE_AUTO_FULL):
            tools += [
                {
                    "name": "reload_config_entry",
                    "description": "Reload an integration config entry (safe fix for SETUP_RETRY / transient errors).",
                    "input_schema": {
                        "type": "object",
                        "properties": {"entry_id": {"type": "string"}},
                        "required": ["entry_id"],
                    },
                },
                {
                    "name": "reload_yaml",
                    "description": "Reload YAML configuration for a domain without restarting.",
                    "input_schema": {
                        "type": "object",
                        "properties": {"domain": {"type": "string", "enum": RELOADABLE}},
                        "required": ["domain"],
                    },
                },
            ]
            if self.collector.supervisor.available:
                tools += [
                    {
                        "name": "restart_addon",
                        "description": "Restart (or start, if stopped/error) an add-on.",
                        "input_schema": {
                            "type": "object",
                            "properties": {"slug": {"type": "string"}},
                            "required": ["slug"],
                        },
                    },
                    {
                        "name": "apply_supervisor_suggestion",
                        "description": "Apply a fix suggested by the Supervisor resolution center (by suggestion uuid).",
                        "input_schema": {
                            "type": "object",
                            "properties": {"uuid": {"type": "string"}},
                            "required": ["uuid"],
                        },
                    },
                ]
        if self.mode == MODE_AUTO_FULL:
            tools += [
                {
                    "name": "write_config_file",
                    "description": (
                        "Overwrite a YAML file under the config folder with new full content. "
                        "A backup is made first; the whole configuration is validated afterwards "
                        "and the change is rolled back automatically if validation fails. "
                        "Never put secrets in content – use !secret references."
                    ),
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "content": {"type": "string", "description": "complete new file content"},
                            "reason": {"type": "string"},
                        },
                        "required": ["path", "content", "reason"],
                    },
                },
                {
                    "name": "request_restart",
                    "description": (
                        "Ask for a Home Assistant restart after the report is submitted "
                        "(only if a fix truly needs it)."
                    ),
                    "input_schema": {
                        "type": "object",
                        "properties": {"reason": {"type": "string"}},
                        "required": ["reason"],
                    },
                },
            ]
        tools.append(REPORT_TOOL)
        return tools

    # ---------------------------------------------------------------- execution
    async def execute(self, name: str, args: dict[str, Any]) -> str:
        handler = getattr(self, f"_t_{name}", None)
        allowed = {t["name"] for t in self.definitions()}
        if handler is None or name not in allowed:
            return f"Tool '{name}' is not available in mode '{self.mode}'."
        try:
            result = await handler(**args)
        except TypeError as err:
            return f"Bad arguments: {err}"
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Tool %s failed", name, exc_info=True)
            return f"Error: {type(err).__name__}: {err}"
        if not isinstance(result, str):
            result = json.dumps(result, ensure_ascii=False, default=str, indent=1)
        return truncate(redact(result, self.redact_enabled), MAX_TOOL_OUTPUT, "head")

    def _safe_path(self, rel: str) -> Path:
        rel = (rel or "").strip().lstrip("/")
        if rel.startswith("config/"):
            rel = rel[len("config/") :]
        path = (self.config_dir / rel).resolve()
        if path != self.config_dir and self.config_dir not in path.parents:
            raise PermissionError("path outside the config folder")
        parts = set(path.relative_to(self.config_dir).parts)
        if parts & DENIED_DIRS or path.name in DENIED_NAMES or path.suffix.lower() in DENIED_SUFFIXES:
            raise PermissionError("this file is private and cannot be accessed")
        return path

    async def _t_get_core_log_entry(self, id: str) -> Any:  # noqa: A002
        entry = self.collector.capture.get(id)
        if not entry:
            return "Unknown id."
        data = entry.as_dict()
        data["traceback"] = entry.exception or "(none)"
        return data

    async def _t_list_config_dir(self, path: str = "") -> Any:
        target = self._safe_path(path)

        def _list() -> list[str]:
            if not target.is_dir():
                raise FileNotFoundError(path)
            out = []
            for child in sorted(target.iterdir()):
                if child.name in DENIED_NAMES or child.name in DENIED_DIRS:
                    continue
                out.append(child.name + ("/" if child.is_dir() else f"  ({child.stat().st_size} B)"))
            return out[:300]

        return await self.hass.async_add_executor_job(_list)

    async def _t_read_config_file(self, path: str) -> str:
        target = self._safe_path(path)

        def _read() -> str:
            if not target.is_file():
                raise FileNotFoundError(path)
            return target.read_text(encoding="utf-8", errors="replace")[:MAX_READ]

        return await self.hass.async_add_executor_job(_read)

    async def _t_get_config_entries(self, domain: str) -> Any:
        return [
            {
                "entry_id": e.entry_id,
                "title": e.title,
                "state": e.state.value,
                "reason": getattr(e, "reason", None),
                "source": e.source,
                "disabled_by": e.disabled_by,
                "version": e.version,
            }
            for e in self.hass.config_entries.async_entries(domain)
        ]

    async def _t_get_entity_states(self, prefix: str) -> Any:
        states = [s for s in self.hass.states.async_all() if s.entity_id.startswith(prefix)]
        return [
            {
                "entity_id": s.entity_id,
                "state": s.state,
                "attributes": {k: str(v)[:200] for k, v in list(s.attributes.items())[:15]},
                "last_changed": s.last_changed.isoformat(),
            }
            for s in states[:30]
        ]

    async def _t_get_addon_logs(self, slug: str, lines: int = 200) -> str:
        lines = max(20, min(int(lines), ADDON_LOG_LINES + 200))
        return await self.collector.supervisor.get_addon_logs(slug, lines)

    async def _t_get_addon_info(self, slug: str) -> Any:
        info = await self.collector.supervisor.get_json(f"/addons/{slug}/info")
        keep = (
            "name", "slug", "state", "version", "version_latest", "update_available",
            "boot", "watchdog", "options", "network", "host_network", "auto_update", "repository",
        )
        data = {k: info.get(k) for k in keep}
        # add-on options often contain passwords: always redact them
        data["options"] = redact(json.dumps(data.get("options"), ensure_ascii=False), True)
        return data

    async def _find_scrypted(self) -> str | None:
        if self.scrypted_slug:
            return self.scrypted_slug
        data = await self.collector.supervisor.get_json("/addons")
        for addon in data.get("addons", []) if isinstance(data, dict) else []:
            if is_scrypted(addon.get("slug"), addon.get("name")):
                self.scrypted_slug = addon["slug"]
                return self.scrypted_slug
        return None

    async def _t_get_scrypted_logs(self, lines: int = 500, grep: str | None = None) -> str:
        slug = await self._find_scrypted()
        if not slug:
            return "Scrypted add-on is not installed."
        lines = max(50, min(int(lines), SCRYPTED_LOG_LINES * 2))
        text = await self.collector.supervisor.get_addon_logs(slug, lines)
        if grep:
            needle = grep.lower()
            text = "\n".join(l for l in text.splitlines() if needle in l.lower()) or "(no matching lines)"
        return text[-MAX_TOOL_OUTPUT:]

    def _camera(self, name: str) -> CameraConfig:
        cam = self.cameras.get((name or "").lower())
        if cam is None:
            # tolerate partial names ("front" -> "Front Yard")
            matches = [c for k, c in self.cameras.items() if name.lower() in k or k in name.lower()]
            if len(matches) != 1:
                raise KeyError(f"unknown camera '{name}'. Known: {[c.name for c in self.cameras.values()]}")
            cam = matches[0]
        return cam

    async def _t_list_cameras(self) -> Any:
        return [
            {"name": c.name, "host": c.host, "rtsp_main": c.rtsp_main, "rtsp_sub": c.rtsp_sub}
            for c in self.cameras.values()
        ]

    async def _t_camera_get_encode(self, camera: str) -> Any:
        cam = self._camera(camera)
        return {"camera": cam.name, **(await DahuaCamera(self.hass, cam).get_encode())}

    async def _t_camera_set_encode(
        self, camera: str, stream: str, disable_smart_codec: bool = False, **values: Any
    ) -> Any:
        cam = self._camera(camera)
        client = DahuaCamera(self.hass, cam)
        await client.set_encode(stream, values, disable_smart_codec)
        changed = ", ".join(f"{k}={v}" for k, v in values.items() if v is not None)
        if disable_smart_codec:
            changed += (", " if changed else "") + "smart codec off"
        self.actions.append(f"Camera {cam.name} ({stream} stream): {changed}")
        return {"result": "OK", "now": (await client.get_encode()).get(stream)}

    async def _t_reload_config_entry(self, entry_id: str) -> str:
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if not entry:
            return "Unknown entry_id."
        await self.hass.config_entries.async_reload(entry_id)
        self.actions.append(f"Reloaded integration {entry.domain} ({entry.title})")
        ok = entry.state is ConfigEntryState.LOADED
        return f"Reloaded. New state: {entry.state.value}" + ("" if ok else f" (reason: {getattr(entry, 'reason', None)})")

    async def _t_reload_yaml(self, domain: str) -> str:
        if domain not in RELOADABLE:
            return "Domain not reloadable."
        if domain == "all":
            svc_domain, svc = "homeassistant", "reload_all"
        elif domain == "core_config":
            svc_domain, svc = "homeassistant", "reload_core_config"
        else:
            svc_domain, svc = domain, "reload"
        if not self.hass.services.has_service(svc_domain, svc):
            return f"Service {svc_domain}.{svc} does not exist here."
        await self.hass.services.async_call(svc_domain, svc, {}, blocking=True)
        self.actions.append(f"Called {svc_domain}.{svc}")
        return "OK"

    async def _t_restart_addon(self, slug: str) -> str:
        info = await self.collector.supervisor.get_json(f"/addons/{slug}/info")
        action = "restart" if info.get("state") == "started" else "start"
        await self.collector.supervisor.post(f"/addons/{slug}/{action}")
        self.actions.append(f"{action.capitalize()}ed add-on {info.get('name', slug)}")
        new = await self.collector.supervisor.get_json(f"/addons/{slug}/info")
        return f"Done ({action}). State now: {new.get('state')}"

    async def _t_apply_supervisor_suggestion(self, uuid: str) -> str:
        await self.collector.supervisor.post(f"/resolution/suggestion/{uuid}")
        self.actions.append(f"Applied Supervisor suggestion {uuid}")
        return "Applied."

    async def _t_write_config_file(self, path: str, content: str, reason: str) -> str:
        target = self._safe_path(path)
        if target.suffix.lower() not in WRITABLE_SUFFIXES:
            return "Only .yaml/.yml files can be written."
        backup_dir = self.config_dir / DOMAIN / "backups"

        def _write() -> tuple[Path | None, str | None]:
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = None
            old = None
            if target.exists():
                old = target.read_text(encoding="utf-8")
                backup = backup_dir / f"{time.strftime('%Y%m%d-%H%M%S')}_{target.name}"
                shutil.copy2(target, backup)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return backup, old

        backup, old = await self.hass.async_add_executor_job(_write)

        errors = await self._check_config()
        if errors:

            def _restore() -> None:
                if old is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_text(old, encoding="utf-8")

            await self.hass.async_add_executor_job(_restore)
            return f"Configuration check FAILED, change rolled back. Errors:\n{errors}"

        rel = target.relative_to(self.config_dir)
        self.actions.append(
            f"Edited {rel} ({reason})" + (f" – backup: {backup.relative_to(self.config_dir)}" if backup else "")
        )
        return "Written and configuration check passed. Remember to reload the domain or request a restart."

    async def _check_config(self) -> str | None:
        try:
            from homeassistant.helpers.check_config import async_check_ha_config_file
        except ImportError:  # pragma: no cover
            return None
        result = await async_check_ha_config_file(self.hass)
        errors = getattr(result, "errors", [])
        if not errors:
            return None
        return "\n".join(str(getattr(e, "message", e)) for e in errors)[:3000]

    async def _t_request_restart(self, reason: str) -> str:
        self.restart_requested = reason
        return "Restart will be performed after the report is submitted."
