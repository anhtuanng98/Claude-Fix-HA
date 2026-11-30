"""Runs one analysis: collect logs -> Claude (with tools) -> report."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .camera import parse_cameras
from .claude_client import ClaudeAuthError, ClaudeClient
from .const import (
    CONF_CAMERAS,
    CONF_INCLUDE_ADDONS,
    CONF_INCLUDE_HOST,
    CONF_INCLUDE_WARNINGS,
    CONF_LANGUAGE,
    CONF_MAX_TURNS,
    CONF_MODE,
    CONF_NOTIFY,
    CONF_REDACT,
    DEFAULT_INCLUDE_ADDONS,
    DEFAULT_INCLUDE_HOST,
    DEFAULT_INCLUDE_WARNINGS,
    DEFAULT_LANGUAGE,
    DEFAULT_MAX_TURNS,
    DEFAULT_MODE,
    DEFAULT_NOTIFY,
    DEFAULT_REDACT,
    DOMAIN,
    EVENT_REPORT,
    HISTORY_SIZE,
    LANGUAGES,
    MODE_AUTO_FULL,
    MODE_AUTO_SAFE,
    NOTIFICATION_ID,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
)
from .fixer import Toolset
from .scrypted import SCRYPTED_KNOWLEDGE
from .log_collector import FAILED_ENTRY_STATES, LogCollector, Snapshot
from .util import redact, truncate

_LOGGER = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert Home Assistant engineer embedded inside a user's Home Assistant \
instance as the "Claude Assistant" integration. You receive a snapshot of current problems: core/integration \
log errors, failed config entries, repair issues, Supervisor resolution-center issues, add-on, Supervisor \
and host log errors.

Your job:
1. Group related entries into distinct problems and find the most likely ROOT CAUSE of each.
2. Use the read-only tools to investigate when the snapshot is not enough (read YAML files, full tracebacks, \
add-on logs/info, entity states, config entries). Investigate efficiently – a few targeted calls.
3. {mode_instructions}
4. Finish by calling submit_report exactly once. Write every human-readable field in {language}. \
fix_steps must be concrete: exact UI paths (Settings > Devices & services > ...), YAML snippets, \
or commands. Put YAML in fenced code blocks inside a step.

Rules:
- Ignore pure noise (e.g. one-off deprecation warnings) unless asked; mark it severity info / status ignored.
- Never invent entity ids, file contents or options – check with tools.
- Never ask for, print or write secrets; use !secret references.
- Prefer the least invasive fix. Do not uninstall, delete or downgrade anything.
- If something is caused by an external device/network/cloud, say so and give checks the user can do.
- Values like ***, <token>, <email>, <hex> are redactions done on purpose – do not treat them as errors.

Environment: Home Assistant {ha_version}, installation type: {install_type}, \
Supervisor API: {supervisor}. Local time: {now}."""

MODE_TEXT = {
    "suggest": (
        "Mode SUGGEST: you cannot change anything. Explain the cause and give step-by-step fixes "
        "the user can apply. status must be 'needs_user' (or 'ignored')."
    ),
    MODE_AUTO_SAFE: (
        "Mode AUTO_SAFE: you MAY apply low-risk fixes yourself – reload a failed integration, reload "
        "YAML, restart/start an add-on, apply a Supervisor suggestion – when you are confident it helps. "
        "Verify the result afterwards. Anything else (editing files, restarting Home Assistant) must be "
        "given as fix_steps with status 'needs_user'."
    ),
    MODE_AUTO_FULL: (
        "Mode AUTO_FULL: you MAY apply fixes yourself, including editing YAML files under /config "
        "(validated + auto-rollback) and requesting a Home Assistant restart. Only make an edit when you "
        "are confident; keep the rest of the file byte-identical. Report every action in actions_taken."
    ),
}

SEVERITY_ICON = {"critical": "🔴", "error": "🟠", "warning": "🟡", "info": "🔵"}
STATUS_TEXT = {
    "vi": {
        "fixed": "✅ Đã tự sửa",
        "partially_fixed": "🟢 Đã sửa một phần",
        "needs_user": "🛠️ Cần bạn xử lý",
        "ignored": "➖ Bỏ qua",
    },
    "en": {
        "fixed": "✅ Fixed automatically",
        "partially_fixed": "🟢 Partially fixed",
        "needs_user": "🛠️ Needs your action",
        "ignored": "➖ Ignored",
    },
}
LABELS = {
    "vi": {
        "title": "Claude Assistant – Báo cáo lỗi",
        "summary": "Tóm tắt",
        "component": "Thành phần",
        "cause": "Nguyên nhân",
        "steps": "Cách sửa",
        "actions": "Đã thực hiện",
        "restart": "Home Assistant sẽ khởi động lại",
        "usage": "Token sử dụng",
        "no_errors": "Không phát hiện lỗi nào. Hệ thống đang ổn 👍",
    },
    "en": {
        "title": "Claude Assistant – Error report",
        "summary": "Summary",
        "component": "Component",
        "cause": "Cause",
        "steps": "How to fix",
        "actions": "Actions taken",
        "restart": "Home Assistant will restart",
        "usage": "Token usage",
        "no_errors": "No errors found. Your system looks healthy 👍",
    },
}


def _opt(entry: ConfigEntry, key: str, default: Any) -> Any:
    return entry.options.get(key, entry.data.get(key, default))


class Analyzer:
    """Holds state for the integration and runs analyses."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: ClaudeClient,
        collector: LogCollector,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.client = client
        self.collector = collector
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self.seen: set[str] = set()
        self.last_report: dict[str, Any] | None = None
        self.history: list[dict[str, Any]] = []
        self.running = False
        self.last_snapshot_count = 0
        self.profiles: Any = None
        self.scheduler: Any = None

    # ----------------------------------------------------------------- storage
    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.seen = set(data.get("seen", []))
        self.last_report = data.get("last_report")
        self.history = data.get("history", [])

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "seen": sorted(self.seen)[-5000:],
                "last_report": self.last_report,
                "history": self.history[-HISTORY_SIZE:],
            }
        )

    async def async_clear(self) -> None:
        self.seen.clear()
        self.collector.capture.clear()
        await self._async_save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    def pending_count(self) -> int:
        """Cheap count for the sensor (core errors + failed entries)."""
        return len(self.collector.capture.entries(False)) + sum(
            1 for e in self.hass.config_entries.async_entries() if e.state in FAILED_ENTRY_STATES
        )

    # ---------------------------------------------------------------- analysis
    async def async_analyze(
        self,
        *,
        force: bool = False,
        question: str | None = None,
        mode: str | None = None,
        include_warnings: bool | None = None,
    ) -> dict[str, Any]:
        if self._lock.locked():
            return {"status": "busy"}
        async with self._lock:
            self.running = True
            async_dispatcher_send(self.hass, SIGNAL_UPDATE)
            try:
                return await self._analyze(force, question, mode, include_warnings)
            except Exception as err:
                if isinstance(err, ClaudeAuthError):
                    self.entry.async_start_reauth(self.hass)
                _LOGGER.error("Analysis failed: %s", err)
                result = {
                    "status": "error",
                    "error": str(err),
                    "time": dt_util.now().isoformat(),
                }
                self.last_report = result
                await self._async_save()
                return result
            finally:
                self.running = False
                async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    async def _analyze(
        self,
        force: bool,
        question: str | None,
        mode: str | None,
        include_warnings: bool | None,
    ) -> dict[str, Any]:
        entry = self.entry
        mode = mode or _opt(entry, CONF_MODE, DEFAULT_MODE)
        language = _opt(entry, CONF_LANGUAGE, DEFAULT_LANGUAGE)
        redact_on = _opt(entry, CONF_REDACT, DEFAULT_REDACT)
        if include_warnings is None:
            include_warnings = _opt(entry, CONF_INCLUDE_WARNINGS, DEFAULT_INCLUDE_WARNINGS)

        snap = await self.collector.collect(
            include_warnings=include_warnings,
            include_addons=_opt(entry, CONF_INCLUDE_ADDONS, DEFAULT_INCLUDE_ADDONS),
            include_host=_opt(entry, CONF_INCLUDE_HOST, DEFAULT_INCLUDE_HOST),
        )
        self.last_snapshot_count = snap.problem_count()
        sigs = snap.signatures()
        new = sigs - self.seen

        if snap.empty and not question:
            result = {
                "status": "no_errors",
                "time": dt_util.now().isoformat(),
                "summary": LABELS.get(language, LABELS["en"])["no_errors"],
                "issues": [],
            }
            self.last_report = result
            await self._async_save()
            return result
        if not force and not question and not new:
            return {"status": "no_new_errors", "time": dt_util.now().isoformat()}

        cameras = parse_cameras(_opt(entry, CONF_CAMERAS, ""))
        toolset = Toolset(
            self.hass, self.collector, mode, redact_on, cameras=cameras, scrypted_slug=snap.scrypted_slug
        )
        system = SYSTEM_PROMPT.format(
            mode_instructions=MODE_TEXT.get(mode, MODE_TEXT["suggest"]),
            language=LANGUAGES.get(language, language),
            ha_version=HA_VERSION,
            install_type=await self._install_type(),
            supervisor="available" if self.collector.supervisor.available else "not available",
            now=dt_util.now().strftime("%Y-%m-%d %H:%M"),
        )
        if snap.scrypted_slug or cameras:
            system += "\n" + SCRYPTED_KNOWLEDGE
        user_text = redact(self._render_snapshot(snap, new), redact_on)
        if cameras:
            user_text += "\n\n## Imou/Dahua cameras configured in Claude Assistant (camera_* tools)\n" + "\n".join(
                f"- {c.name} ({c.host})" for c in cameras
            )
        if question:
            user_text += f"\n\n## User question\n{question}"

        messages: list[dict[str, Any]] = [{"role": "user", "content": user_text}]
        tools = toolset.definitions()
        usage = {"input_tokens": 0, "output_tokens": 0}
        report: dict[str, Any] | None = None
        final_text = ""
        max_turns = int(_opt(entry, CONF_MAX_TURNS, DEFAULT_MAX_TURNS))

        for turn in range(max_turns + 1):
            tool_choice = None
            if turn == max_turns:  # last chance: force the report
                tool_choice = {"type": "tool", "name": "submit_report"}
            resp = await self.client.messages(system, messages, tools, tool_choice)
            for key in usage:
                usage[key] += int(resp.get("usage", {}).get(key, 0) or 0)
            content = resp.get("content", [])
            messages.append({"role": "assistant", "content": content})

            tool_uses = [b for b in content if b.get("type") == "tool_use"]
            final_text = "\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
            if not tool_uses:
                break
            results = []
            for block in tool_uses:
                if block["name"] == "submit_report":
                    report = block.get("input") or {}
                    out = "Report received."
                else:
                    _LOGGER.debug("Claude tool call %s %s", block["name"], block.get("input"))
                    out = await toolset.execute(block["name"], block.get("input") or {})
                results.append({"type": "tool_result", "tool_use_id": block["id"], "content": out})
            if report is not None:
                break
            messages.append({"role": "user", "content": results})

        if report is None:
            report = {"summary": final_text or "(no answer)", "issues": []}

        # mark auto-fix actions the model may have forgotten to list
        report.setdefault("issues", [])
        result = {
            "status": "ok",
            "time": dt_util.now().isoformat(),
            "mode": mode,
            "model": self.client.model,
            "summary": report.get("summary", ""),
            "issues": report.get("issues", []),
            "actions": toolset.actions,
            "restart": toolset.restart_requested,
            "usage": usage,
            "question": question,
        }
        self.seen |= sigs
        self.last_report = result
        self.history = (self.history + [
            {k: result[k] for k in ("time", "status", "summary", "mode")}
            | {"issue_count": len(result["issues"])}
        ])[-HISTORY_SIZE:]
        await self._async_save()

        if _opt(entry, CONF_NOTIFY, DEFAULT_NOTIFY):
            persistent_notification.async_create(
                self.hass,
                self.render_markdown(result, language),
                title=LABELS.get(language, LABELS["en"])["title"],
                notification_id=NOTIFICATION_ID,
            )
        self.hass.bus.async_fire(
            EVENT_REPORT,
            {
                "summary": result["summary"],
                "issue_count": len(result["issues"]),
                "fixed_count": sum(1 for i in result["issues"] if i.get("status") == "fixed"),
                "actions": result["actions"],
            },
        )

        if toolset.restart_requested and mode == MODE_AUTO_FULL:
            _LOGGER.warning("Restarting Home Assistant: %s", toolset.restart_requested)
            self.hass.async_create_task(
                self.hass.services.async_call("homeassistant", "restart", {}, blocking=False)
            )
        return result

    async def async_match_entities(
        self, old: list[dict[str, Any]], new: list[dict[str, Any]]
    ) -> list[tuple[int, int]]:
        """Ask Claude to pair entities of a reset device that simple rules could not match."""
        keep = ("entity_id", "domain", "unique_id", "translation_key", "original_name", "original_device_class", "name", "device_class")
        prompt = (
            "A Home Assistant device was reset and re-paired. Pair each OLD entity with the NEW entity that "
            "represents the same function (same domain, same characteristic/sensor). Only pair when confident.\n"
            f"OLD = {json.dumps([{k: o.get(k) for k in keep} for o in old], ensure_ascii=False)}\n"
            f"NEW = {json.dumps([{k: n.get(k) for k in keep} for n in new], ensure_ascii=False)}\n"
            'Answer ONLY with JSON: {"pairs": [[old_index, new_index], ...]}'
        )
        resp = await self.client.messages(
            "You map Home Assistant entities. Reply with JSON only.",
            [{"role": "user", "content": prompt}],
        )
        text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start : end + 1]) if start >= 0 else {}
        return [(int(a), int(b)) for a, b in data.get("pairs", [])]

    async def _install_type(self) -> str:
        try:
            from homeassistant.helpers.system_info import async_get_system_info

            info = await async_get_system_info(self.hass)
            return f"{info.get('installation_type')} (python {info.get('python_version')}, {info.get('arch')})"
        except Exception:  # noqa: BLE001
            return "unknown"

    @staticmethod
    def _render_snapshot(snap: Snapshot, new: set[str]) -> str:
        parts: list[str] = ["# Home Assistant problem snapshot"]
        if snap.core:
            parts.append("\n## Core / integration log (deduplicated, newest first)")
            for e in snap.core:
                is_new = f"core:{e.fp}" in new
                d = e.as_dict()
                parts.append(
                    f"- id={d['id']} {'[NEW] ' if is_new else ''}{d['level']} logger={d['logger']} "
                    f"integration={d['integration']} count={d['count']} last={d['last']} src={d['source']}\n"
                    f"  message: {truncate(e.message, 800, 'head')}"
                )
                if e.exception:
                    tail = "\n".join(e.exception.strip().splitlines()[-6:])
                    parts.append(f"  traceback (tail; full via get_core_log_entry):\n  {tail}")
        if snap.config_entries:
            parts.append("\n## Integrations that failed to load")
            parts += [f"- {json.dumps(c, ensure_ascii=False)}" for c in snap.config_entries]
        if snap.repairs:
            parts.append("\n## Repair issues (Settings > Repairs)")
            parts += [f"- {json.dumps(r, ensure_ascii=False, default=str)}" for r in snap.repairs]
        res = snap.resolution or {}
        if res.get("issues") or res.get("unhealthy") or res.get("unsupported"):
            parts.append("\n## Supervisor resolution center")
            parts.append(
                json.dumps(
                    {k: res.get(k) for k in ("unhealthy", "unsupported", "issues", "suggestions")},
                    ensure_ascii=False,
                    default=str,
                )
            )
        if snap.addons:
            parts.append("\n## Add-ons with errors")
            for slug, info in snap.addons.items():
                parts.append(
                    f"### {info.get('name')} (slug={slug}, state={info.get('state')}, "
                    f"version={info.get('version')}, update_available={info.get('update_available')})"
                )
                for f in info.get("scrypted_findings", []):
                    parts.append(f"FINDING: {json.dumps(f, ensure_ascii=False)}")
                if info.get("log_error"):
                    parts.append(f"(could not read logs: {info['log_error']})")
                parts += info.get("lines", [])
        if snap.supervisor_lines:
            parts.append("\n## Supervisor log errors")
            parts += snap.supervisor_lines
        if snap.host_lines:
            parts.append("\n## Host (OS) log errors")
            parts += snap.host_lines
        if snap.notes:
            parts.append("\n## Collector notes")
            parts += [f"- {n}" for n in snap.notes]
        return "\n".join(parts)

    @staticmethod
    def render_markdown(result: dict[str, Any], language: str) -> str:
        lab = LABELS.get(language, LABELS["en"])
        st = STATUS_TEXT.get(language, STATUS_TEXT["en"])
        out = [f"**{lab['summary']}:** {result.get('summary', '')}"]
        for i, issue in enumerate(result.get("issues", []), 1):
            icon = SEVERITY_ICON.get(issue.get("severity", ""), "•")
            out.append(f"\n### {i}. {icon} {issue.get('title', '')}")
            out.append(f"{st.get(issue.get('status', ''), issue.get('status', ''))} · "
                       f"{lab['component']}: `{issue.get('component', '')}`")
            if issue.get("cause"):
                out.append(f"\n**{lab['cause']}:** {issue['cause']}")
            steps = issue.get("fix_steps") or []
            if steps and issue.get("status") != "fixed":
                out.append(f"\n**{lab['steps']}:**")
                out += [f"{n}. {s}" for n, s in enumerate(steps, 1)]
            if issue.get("actions_taken"):
                out.append(f"\n**{lab['actions']}:** " + "; ".join(issue["actions_taken"]))
        if result.get("actions"):
            out.append(f"\n---\n**{lab['actions']}:**")
            out += [f"- {a}" for a in result["actions"]]
        if result.get("restart"):
            out.append(f"\n⚠️ {lab['restart']}: {result['restart']}")
        usage = result.get("usage") or {}
        out.append(
            f"\n<sub>{result.get('model')} · {lab['usage']}: "
            f"{usage.get('input_tokens', 0)} in / {usage.get('output_tokens', 0)} out</sub>"
        )
        return "\n".join(out)
