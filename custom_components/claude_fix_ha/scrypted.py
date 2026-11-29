"""Scrypted add-on support: log parsing + HomeKit streaming knowledge."""

from __future__ import annotations

import re
from typing import Any

from .util import normalise, strip_ansi

SCRYPTED_LOG_LINES = 1500
SCRYPTED_MAX_LINES = 150

SCRYPTED_LINE_RE = re.compile(
    r"(?i)(codec must be|h\.?265|hevc|key ?frame|idr|i-?frame|prebuffer|rebroadcast|"
    r"stream may fail|transcod|bitrate|timed? ?out|reconnect|connection (?:closed|reset)|"
    r"\berror\b|\bfail|unable|refused|unauthori[sz]ed|\b401\b|\b404\b|no video|"
    r"stream (?:ended|stopped|offline)|packet loss|rtsp.*(?:teardown|eof))"
)
CODEC_RE = re.compile(
    r"(?i)(?P<camera>[^\[\]\n:]+?)\s+video codec must be (?P<want>\w+(?:\.\d+)?) but is (?P<got>\w+(?:\.\d+)?)"
)
PLUGIN_RE = re.compile(r"^\s*\[(?P<plugin>[^\]]+)\]")


def is_scrypted(slug: str | None, name: str | None) -> bool:
    return "scrypted" in (slug or "").lower() or "scrypted" in (name or "").lower()


def parse_scrypted_logs(text: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Return (relevant lines, structured findings)."""
    lines: dict[str, str] = {}
    findings: dict[str, dict[str, Any]] = {}
    for raw in strip_ansi(text).splitlines():
        line = raw.rstrip()
        if not line or not SCRYPTED_LINE_RE.search(line):
            continue
        lines[normalise(line)] = line[:600]
        m = CODEC_RE.search(line)
        if m:
            camera = m.group("camera").strip().strip("-:").strip()
            key = f"codec:{camera}"
            f = findings.setdefault(
                key,
                {
                    "camera": camera,
                    "problem": "wrong_video_codec",
                    "expected": m.group("want"),
                    "actual": m.group("got"),
                    "count": 0,
                },
            )
            f["count"] += 1
        elif re.search(r"(?i)key ?frame|idr|i-?frame", line):
            p = PLUGIN_RE.search(line)
            key = f"keyframe:{normalise(line)[:80]}"
            findings.setdefault(
                key,
                {"problem": "keyframe_interval", "plugin": p.group("plugin") if p else None, "line": line[:300], "count": 0},
            )["count"] += 1
    return list(lines.values())[-SCRYPTED_MAX_LINES:], list(findings.values())


SCRYPTED_KNOWLEDGE = """
## Scrypted + Apple HomeKit expertise (apply when Scrypted problems are present)
- HomeKit only accepts H.264 video. "<camera> video codec must be h264 but is h265" means the camera stream
  is H.265/HEVC: change the camera encoder to H.264 (main AND sub stream). Turning off "smart codec"
  (H.264+/H.265+) is often required. Transcoding in Scrypted (HomeKit settings of the camera > Transcode
  Video / debug mode) is only a temporary workaround: high CPU, lower quality, slower start.
- Fast HomeKit loading needs: H.264 High/Main profile, FPS 15-20 (10-30 ok), keyframe interval 4 s
  (frame interval / GOP = 4 x FPS, e.g. 15 fps -> 60, 20 fps -> 80), VBR. Main stream ~1080p/2K at
  2-4 Mbit, sub stream 640x360..720p at ~0.5-1 Mbit, H.264 too. A long GOP (e.g. 100-250 frames, common
  default on Imou/Dahua) is the #1 cause of slow live view in Home app.
- Scrypted side: Rebroadcast plugin enabled with prebuffer on the main stream; in the camera's Rebroadcast
  settings assign streams (Local = main, Remote/Low resolution = sub); RTSP transport TCP; HomeKit plugin
  -> camera in "Accessory mode" (paired separately, not bridged) is the most reliable/fastest; enable the
  Snapshot plugin so tiles load instantly; reload the HomeKit plugin after codec changes; rebooting Home
  hubs (HomePod/Apple TV) helps after big changes. The Scrypted add-on needs host networking (default).
- Imou cameras are Dahua OEM: RTSP main = rtsp://admin:<SAFETY_CODE>@<ip>:554/cam/realmonitor?channel=1&subtype=0
  sub = ...&subtype=1 (safety code is printed on the camera label / shown in the Imou Life app; for newer
  firmware the device password set in the app). Encoder settings can be changed with the camera_* tools
  (Dahua CGI), Dahua ConfigTool/SmartPSS, or in the Imou Life app when the model exposes it. Some Imou
  models only offer H.265 on the main stream; then use the H.264 sub stream for HomeKit or transcode.
- Explain fixes in terms of Scrypted UI paths: Scrypted Management Console > Devices > <camera> >
  Settings (Rebroadcast / HomeKit / Snapshot tabs), Plugins > HomeKit > Reload.
"""
