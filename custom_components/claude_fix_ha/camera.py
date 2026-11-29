"""Read / change the video encoder of Imou / Dahua cameras via the Dahua CGI API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from homeassistant.core import HomeAssistant
from homeassistant.helpers.httpx_client import get_async_client

STREAMS = {"main": "MainFormat[0]", "sub": "ExtraFormat[0]", "sub2": "ExtraFormat[1]"}
VIDEO_FIELDS = {
    "compression": "Video.Compression",  # H.264 / H.265 / MJPG
    "fps": "Video.FPS",
    "gop": "Video.GOP",  # frames between keyframes
    "bitrate_kbps": "Video.BitRate",
    "bitrate_control": "Video.BitRateControl",  # CBR / VBR
    "profile": "Video.Profile",  # Baseline / Main / High
    "width": "Video.Width",
    "height": "Video.Height",
}
KEEP_SUFFIX = tuple(VIDEO_FIELDS.values()) + ("VideoEnable", "AudioEnable", "Audio.Compression")


@dataclass
class CameraConfig:
    name: str
    host: str
    username: str
    password: str

    @property
    def rtsp_main(self) -> str:
        return f"rtsp://{self.username}:***@{self.host}:554/cam/realmonitor?channel=1&subtype=0"

    @property
    def rtsp_sub(self) -> str:
        return f"rtsp://{self.username}:***@{self.host}:554/cam/realmonitor?channel=1&subtype=1"


def parse_cameras(text: str | None) -> list[CameraConfig]:
    """One camera per line: name | ip[:port] | username | password."""
    cams: list[CameraConfig] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|", 3)]
        if len(parts) == 3:
            parts.insert(2, "admin")
        if len(parts) != 4 or not parts[1]:
            continue
        cams.append(CameraConfig(*parts))
    return cams


class DahuaCamera:
    """Small Dahua/Imou CGI client (digest auth)."""

    def __init__(self, hass: HomeAssistant, cfg: CameraConfig) -> None:
        self.hass = hass
        self.cfg = cfg

    async def _request(self, query: str) -> str:
        client: httpx.AsyncClient = get_async_client(self.hass, verify_ssl=False)
        url = f"http://{self.cfg.host}/cgi-bin/configManager.cgi?{query}"
        try:
            resp = await client.get(
                url, auth=httpx.DigestAuth(self.cfg.username, self.cfg.password), timeout=15
            )
        except httpx.HTTPError as err:
            raise ConnectionError(
                f"cannot reach camera {self.cfg.host} over HTTP ({type(err).__name__}). "
                "Some Imou models have the HTTP/CGI API disabled; use the Imou Life app or Dahua ConfigTool."
            ) from err
        if resp.status_code == 401:
            raise PermissionError(
                "camera rejected the username/password (Imou: user 'admin', password = safety code "
                "on the camera label or the device password set in Imou Life)"
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"camera returned HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.text

    async def get_encode(self) -> dict[str, Any]:
        text = await self._request("action=getConfig&name=Encode")
        result: dict[str, dict[str, str]] = {}
        for line in text.splitlines():
            if "=" not in line:
                continue
            key, _, value = line.strip().partition("=")
            if not key.startswith("table.Encode[0]."):
                continue
            rest = key[len("table.Encode[0].") :]
            for stream, prefix in STREAMS.items():
                if rest.startswith(prefix + ".") and rest.endswith(KEEP_SUFFIX):
                    result.setdefault(stream, {})[rest[len(prefix) + 1 :]] = value
        if not result:
            raise RuntimeError(f"unexpected answer from camera: {text[:300]}")
        # smart codec (H.264+/H.265+) state, best effort
        try:
            smart = await self._request("action=getConfig&name=SmartEncode")
            result["smart_codec"] = {
                k.split(".", 1)[1]: v
                for k, v in (l.strip().partition("=")[::2] for l in smart.splitlines() if "=" in l)
            }
        except Exception:  # noqa: BLE001
            pass
        result["rtsp"] = {"main": self.cfg.rtsp_main, "sub": self.cfg.rtsp_sub}
        return result

    async def set_encode(self, stream: str, values: dict[str, Any], disable_smart_codec: bool) -> str:
        if stream not in STREAMS:
            raise ValueError("stream must be main, sub or sub2")
        prefix = f"Encode[0].{STREAMS[stream]}."
        params = []
        for field, value in values.items():
            if value is None or field not in VIDEO_FIELDS:
                continue
            params.append(f"{prefix}{VIDEO_FIELDS[field]}={value}")
        if not params and not disable_smart_codec:
            return "nothing to change"
        if disable_smart_codec:
            await self._request("action=setConfig&SmartEncode[0].Enable=false")
        if params:
            text = await self._request("action=setConfig&" + "&".join(params))
            if "OK" not in text.upper():
                raise RuntimeError(f"camera refused the change: {text[:300]}")
        return "OK"
