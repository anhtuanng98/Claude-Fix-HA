"""Helpers: redaction, normalisation, truncation."""

from __future__ import annotations

import hashlib
import re

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

_REDACT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # key=value / key: value secrets
    (
        re.compile(
            r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|token|password|passwd|pwd|"
            r"secret|client[_-]?secret|auth(?:orization)?|webhook[_-]?id)\b(\s*[\"']?\s*[:=]\s*[\"']?)"
            r"([^\s\"',;&}]+)"
        ),
        r"\1\2***",
    ),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer ***"),
    (re.compile(r"sk-ant-[A-Za-z0-9\-_]+"), "sk-ant-***"),
    # JWT
    (re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "<jwt>"),
    # URL credentials  scheme://user:pass@host
    (re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), r"\1***:***@"),
    # e-mail
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
    # long hex / base64-ish strings (keys, tokens)
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "<hex>"),
    (
        re.compile(r"\b(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Za-z])[A-Za-z0-9+_-]{40,}={0,2}"),
        "<token>",
    ),
]

_NORMALISE_RE = [
    re.compile(r"^\s*\[?\d{2,4}[-/]\d{2}[-/]\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\]?\s*"),
    re.compile(r"0x[0-9a-fA-F]+"),
    re.compile(r"\d+"),
]


def redact(text: str, enabled: bool = True) -> str:
    """Remove secrets from text before it leaves Home Assistant."""
    if not text or not enabled:
        return text or ""
    for pattern, repl in _REDACT_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text or "")


def normalise(line: str) -> str:
    """Make a log line comparable across occurrences (drop times / numbers)."""
    line = strip_ansi(line)
    for pattern in _NORMALISE_RE:
        line = pattern.sub("#", line)
    return line.strip()[:300]


def fingerprint(*parts: str | None) -> str:
    raw = "|".join(p or "" for p in parts)
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:16]


def truncate(text: str, limit: int, keep: str = "tail") -> str:
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    if keep == "head":
        return text[:limit] + "\n…[truncated]"
    return "…[truncated]\n" + text[-limit:]


def integration_from_logger(name: str | None) -> str | None:
    """homeassistant.components.mqtt.client -> mqtt."""
    if not name:
        return None
    parts = name.split(".")
    if len(parts) > 2 and parts[0] == "homeassistant" and parts[1] == "components":
        return parts[2]
    if len(parts) > 1 and parts[0] == "custom_components":
        return parts[1]
    return None
