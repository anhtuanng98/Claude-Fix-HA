"""Collect errors from Home Assistant core, integrations, add-ons, Supervisor and host."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import logging
import os
import re
import threading
import time
import traceback
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import (
    ADDON_LOG_LINES,
    DOMAIN,
    MAX_CORE_ENTRIES,
    MAX_LINES_PER_ADDON,
    MAX_TRACEBACK,
    SUPERVISOR_LOG_LINES,
)
from .scrypted import SCRYPTED_LOG_LINES, is_scrypted, parse_scrypted_logs
from .util import fingerprint, integration_from_logger, normalise, strip_ansi, truncate

_LOGGER = logging.getLogger(__name__)

ERROR_LINE_RE = re.compile(
    r"(?i)\b(error|exception|traceback|fatal|critical|failed|failure|panic|segfault|"
    r"refused|timed? ?out|unavailable|cannot|can't|unable)\b"
)
WARNING_LINE_RE = re.compile(r"(?i)\b(warn|warning)\b")
FAILED_ENTRY_STATES = {
    ConfigEntryState.SETUP_ERROR,
    ConfigEntryState.SETUP_RETRY,
    ConfigEntryState.FAILED_UNLOAD,
    ConfigEntryState.MIGRATION_ERROR,
}


@dataclass
class CoreEntry:
    """One distinct error/warning from the Home Assistant Python logger."""

    fp: str
    level: str
    logger: str
    integration: str | None
    message: str
    source: str
    exception: str = ""
    count: int = 1
    first: float = field(default_factory=time.time)
    last: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.fp,
            "level": self.level,
            "logger": self.logger,
            "integration": self.integration,
            "message": self.message,
            "source": self.source,
            "count": self.count,
            "first": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.first)),
            "last": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.last)),
            "has_traceback": bool(self.exception),
        }


class CoreLogCapture(logging.Handler):
    """Logging handler that keeps a de-duplicated list of warnings/errors."""

    def __init__(self, max_entries: int = 300) -> None:
        super().__init__(level=logging.WARNING)
        self._entries: OrderedDict[str, CoreEntry] = OrderedDict()
        self._max = max_entries
        self._lock_ = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:  # runs in any thread
        try:
            if record.name.startswith(f"custom_components.{DOMAIN}"):
                return
            exc_text = ""
            exc_type = ""
            if record.exc_info and record.exc_info[0] is not None:
                exc_type = record.exc_info[0].__name__
                exc_text = "".join(traceback.format_exception(*record.exc_info))
            template = str(record.msg)[:300]
            fp = fingerprint(record.name, template, exc_type)
            try:
                message = record.getMessage()
            except Exception:  # noqa: BLE001
                message = template
            self.add(
                fp=fp,
                level=record.levelname,
                logger=record.name,
                message=message,
                source=f"{record.pathname}:{record.lineno}",
                exception=exc_text,
                when=record.created,
            )
        except Exception:  # noqa: BLE001 - a log handler must never raise
            self.handleError(record)

    def add(
        self,
        *,
        fp: str,
        level: str,
        logger: str,
        message: str,
        source: str,
        exception: str = "",
        when: float | None = None,
        count: int = 1,
        first: float | None = None,
    ) -> None:
        when = when or time.time()
        with self._lock_:
            entry = self._entries.get(fp)
            if entry:
                entry.count += count
                entry.last = max(entry.last, when)
                entry.message = truncate(message, 1500, "head")
                if exception:
                    entry.exception = truncate(exception, MAX_TRACEBACK)
                self._entries.move_to_end(fp)
                return
            self._entries[fp] = CoreEntry(
                fp=fp,
                level=level,
                logger=logger,
                integration=integration_from_logger(logger),
                message=truncate(message, 1500, "head"),
                source=source,
                exception=truncate(exception, MAX_TRACEBACK),
                count=count,
                first=first or when,
                last=when,
            )
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)

    def entries(self, include_warnings: bool) -> list[CoreEntry]:
        with self._lock_:
            items = list(self._entries.values())
        if not include_warnings:
            items = [e for e in items if e.level in ("ERROR", "CRITICAL")]
        return items

    def get(self, fp: str) -> CoreEntry | None:
        with self._lock_:
            return self._entries.get(fp)

    def clear(self) -> None:
        with self._lock_:
            self._entries.clear()


class SupervisorApi:
    """Tiny wrapper around the Supervisor REST API (HA OS / Supervised only)."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        self._token = os.environ.get("SUPERVISOR_TOKEN")
        self._base = f"http://{os.environ.get('SUPERVISOR', 'supervisor')}"

    @property
    def available(self) -> bool:
        return bool(self._token)

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def get_json(self, path: str) -> Any:
        async with self._session.get(
            f"{self._base}{path}",
            headers=self._headers,
            timeout=aiohttp.ClientTimeout(total=30),
        ) as resp:
            resp.raise_for_status()
            body = await resp.json()
            return body.get("data", body)

    async def get_logs(self, path: str, lines: int) -> str:
        """Fetch the last *lines* journal lines of a component."""
        headers = {
            **self._headers,
            "Accept": "text/plain",
            "Range": f"entries=:-{lines - 1}:{lines}",
        }
        async with self._session.get(
            f"{self._base}{path}",
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=30),
        ) as resp:
            resp.raise_for_status()
            return strip_ansi(await resp.text())

    async def get_addon_logs(self, slug: str, lines: int) -> str:
        try:
            async with self._session.get(
                f"{self._base}/addons/{slug}/logs/latest",
                headers={**self._headers, "Accept": "text/plain"},
                params={"lines": str(lines)},
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                resp.raise_for_status()
                return strip_ansi(await resp.text())
        except aiohttp.ClientResponseError:
            # Older Supervisor without /logs/latest
            return await self.get_logs(f"/addons/{slug}/logs", lines)

    async def post(self, path: str, data: dict | None = None) -> Any:
        async with self._session.post(
            f"{self._base}{path}",
            headers=self._headers,
            json=data or {},
            timeout=aiohttp.ClientTimeout(total=120),
        ) as resp:
            text = await resp.text()
            if resp.status >= 400:
                raise RuntimeError(f"HTTP {resp.status}: {text[:500]}")
            return text


def filter_error_lines(
    text: str, include_warnings: bool, max_lines: int = MAX_LINES_PER_ADDON
) -> list[str]:
    """Keep only error-looking lines (plus traceback continuation lines)."""
    out: list[str] = []
    in_trace = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line:
            in_trace = False
            continue
        is_err = bool(ERROR_LINE_RE.search(line))
        is_warn = include_warnings and bool(WARNING_LINE_RE.search(line))
        if is_err or is_warn:
            out.append(line[:600])
            in_trace = "traceback" in line.lower()
        elif in_trace and (line.startswith((" ", "\t")) or ": " in line):
            out.append(line[:600])
        else:
            in_trace = False
    # de-duplicate identical lines, keep the latest occurrences
    seen: dict[str, str] = {}
    for line in out:
        seen[normalise(line)] = line
    lines = list(seen.values())
    return lines[-max_lines:]


@dataclass
class Snapshot:
    """Everything collected in one pass."""

    core: list[CoreEntry] = field(default_factory=list)
    config_entries: list[dict[str, Any]] = field(default_factory=list)
    repairs: list[dict[str, Any]] = field(default_factory=list)
    resolution: dict[str, Any] = field(default_factory=dict)
    addons: dict[str, dict[str, Any]] = field(default_factory=dict)
    supervisor_lines: list[str] = field(default_factory=list)
    host_lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    scrypted_slug: str | None = None

    def signatures(self) -> set[str]:
        """Stable ids of every problem, used to decide if something is new."""
        sigs = {f"core:{e.fp}" for e in self.core}
        sigs |= {f"entry:{c['entry_id']}:{c['state']}" for c in self.config_entries}
        sigs |= {f"repair:{r['domain']}:{r['issue_id']}" for r in self.repairs}
        for issue in self.resolution.get("issues", []):
            sigs.add(f"resolution:{issue.get('type')}:{issue.get('context')}:{issue.get('reference')}")
        for slug, info in self.addons.items():
            for line in info.get("lines", []):
                sigs.add(f"addon:{slug}:{fingerprint(normalise(line))}")
            if info.get("state") == "error":
                sigs.add(f"addon:{slug}:state_error")
            for f in info.get("scrypted_findings", []):
                sigs.add(f"scrypted:{f.get('problem')}:{f.get('camera') or f.get('line')}")
        for line in self.supervisor_lines:
            sigs.add(f"supervisor:{fingerprint(normalise(line))}")
        for line in self.host_lines:
            sigs.add(f"host:{fingerprint(normalise(line))}")
        return sigs

    @property
    def empty(self) -> bool:
        return not (
            self.core
            or self.config_entries
            or self.repairs
            or self.resolution.get("issues")
            or any(a.get("lines") or a.get("state") == "error" for a in self.addons.values())
            or self.supervisor_lines
            or self.host_lines
        )

    def problem_count(self) -> int:
        return (
            len(self.core)
            + len(self.config_entries)
            + len(self.repairs)
            + len(self.resolution.get("issues", []))
            + sum(1 for a in self.addons.values() if a.get("lines") or a.get("state") == "error")
            + (1 if self.supervisor_lines else 0)
            + (1 if self.host_lines else 0)
        )


class LogCollector:
    """Gathers a Snapshot of all problems."""

    def __init__(
        self, hass: HomeAssistant, capture: CoreLogCapture, supervisor: SupervisorApi
    ) -> None:
        self.hass = hass
        self.capture = capture
        self.supervisor = supervisor

    def import_system_log(self) -> None:
        """Pull entries HA logged before this integration started (system_log)."""
        handler = self.hass.data.get("system_log")
        records = getattr(handler, "records", None)
        if records is None:
            return
        try:
            items = records.to_list()
        except Exception:  # noqa: BLE001
            return
        for item in items:
            try:
                name = item.get("name", "")
                if name.startswith(f"custom_components.{DOMAIN}"):
                    continue
                messages = item.get("message") or [""]
                exception = item.get("exception") or ""
                exc_type = exception.strip().splitlines()[-1].split(":")[0] if exception else ""
                source = item.get("source") or ("", 0)
                fp = fingerprint(name, messages[0][:300], exc_type)
                if self.capture.get(fp):
                    continue
                self.capture.add(
                    fp=fp,
                    level=item.get("level", "ERROR"),
                    logger=name,
                    message="\n".join(messages[-3:]),
                    source=f"{source[0]}:{source[1]}" if len(source) == 2 else str(source),
                    exception=exception,
                    when=item.get("timestamp"),
                    first=item.get("first_occurred"),
                    count=item.get("count", 1),
                )
            except Exception:  # noqa: BLE001
                continue

    async def collect(
        self,
        include_warnings: bool,
        include_addons: bool,
        include_host: bool,
    ) -> Snapshot:
        snap = Snapshot()
        self.import_system_log()
        core = self.capture.entries(include_warnings)
        core.sort(key=lambda e: e.last, reverse=True)
        snap.core = core[:MAX_CORE_ENTRIES]

        for entry in self.hass.config_entries.async_entries():
            if entry.state in FAILED_ENTRY_STATES:
                snap.config_entries.append(
                    {
                        "entry_id": entry.entry_id,
                        "domain": entry.domain,
                        "title": entry.title,
                        "state": entry.state.value,
                        "reason": getattr(entry, "reason", None),
                    }
                )

        try:
            registry = ir.async_get(self.hass)
            for (domain, issue_id), issue in registry.issues.items():
                if not issue.active or issue.dismissed_version or domain == DOMAIN:
                    continue
                snap.repairs.append(
                    {
                        "domain": domain,
                        "issue_id": issue_id,
                        "severity": str(issue.severity) if issue.severity else None,
                        "translation_key": issue.translation_key,
                        "placeholders": issue.translation_placeholders,
                        "is_fixable": issue.is_fixable,
                        "learn_more_url": issue.learn_more_url,
                    }
                )
        except Exception as err:  # noqa: BLE001
            snap.notes.append(f"Could not read repairs: {err}")

        if not self.supervisor.available:
            snap.notes.append(
                "Supervisor API not available (Home Assistant Container/Core install): "
                "add-on, Supervisor and host logs were not collected."
            )
            return snap

        try:
            snap.resolution = await self.supervisor.get_json("/resolution/info")
        except Exception as err:  # noqa: BLE001
            snap.notes.append(f"Could not read Supervisor resolution center: {err}")

        try:
            snap.supervisor_lines = filter_error_lines(
                await self.supervisor.get_logs("/supervisor/logs", SUPERVISOR_LOG_LINES),
                include_warnings,
            )
        except Exception as err:  # noqa: BLE001
            snap.notes.append(f"Could not read Supervisor logs: {err}")

        if include_host:
            try:
                snap.host_lines = filter_error_lines(
                    await self.supervisor.get_logs("/host/logs", SUPERVISOR_LOG_LINES),
                    include_warnings,
                )
            except Exception as err:  # noqa: BLE001
                snap.notes.append(f"Could not read host logs: {err}")

        if include_addons:
            try:
                data = await self.supervisor.get_json("/addons")
                addons = data.get("addons", []) if isinstance(data, dict) else []
            except Exception as err:  # noqa: BLE001
                snap.notes.append(f"Could not list add-ons: {err}")
                addons = []
            for addon in addons:
                slug = addon.get("slug")
                state = addon.get("state")
                if not slug or state not in ("started", "error"):
                    continue
                info: dict[str, Any] = {
                    "name": addon.get("name"),
                    "state": state,
                    "version": addon.get("version"),
                    "update_available": addon.get("update_available"),
                    "lines": [],
                }
                scrypted = is_scrypted(slug, addon.get("name"))
                try:
                    if scrypted:
                        snap.scrypted_slug = slug
                        text = await self.supervisor.get_addon_logs(slug, SCRYPTED_LOG_LINES)
                        info["lines"], info["scrypted_findings"] = parse_scrypted_logs(text)
                    else:
                        text = await self.supervisor.get_addon_logs(slug, ADDON_LOG_LINES)
                        info["lines"] = filter_error_lines(text, include_warnings)
                except Exception as err:  # noqa: BLE001
                    info["log_error"] = str(err)
                if info["lines"] or state == "error" or info.get("scrypted_findings"):
                    snap.addons[slug] = info
        return snap
