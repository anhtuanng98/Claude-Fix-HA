"""Scrypted log parsing, Supervisor collection and Imou/Dahua camera tools."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.claude_fix_ha.camera import DahuaCamera, parse_cameras
from custom_components.claude_fix_ha.fixer import Toolset
from custom_components.claude_fix_ha.log_collector import CoreLogCapture, LogCollector, SupervisorApi
from custom_components.claude_fix_ha.scrypted import parse_scrypted_logs

LOG = """\
[HomeKit]: Front Yard video codec must be h264 but is h265. This stream may fail. Read the instructions in the HomeKit Plugin to properly configure your camera codec.
[HomeKit]: Front Yard video codec must be h264 but is h265. This stream may fail.
[Rebroadcast Plugin]: Front Yard: prebuffer started rtsp://admin:SECRET1@192.168.1.50:554/cam/realmonitor?channel=1&subtype=0
[Rebroadcast Plugin]: keyframe interval 10.4s is too long
[Scrypted]: plugin loaded
"""

ENCODE = """table.Encode[0].MainFormat[0].Video.Compression=H.265
table.Encode[0].MainFormat[0].Video.FPS=25
table.Encode[0].MainFormat[0].Video.GOP=250
table.Encode[0].ExtraFormat[0].Video.Compression=H.264
table.Encode[0].ExtraFormat[0].Video.GOP=50
table.Encode[0].MainFormat[0].Video.Quality=4
"""


def test_parse():
    lines, findings = parse_scrypted_logs(LOG)
    codec = [f for f in findings if f["problem"] == "wrong_video_codec"]
    assert codec == [
        {"camera": "Front Yard", "problem": "wrong_video_codec", "expected": "h264", "actual": "h265", "count": 2}
    ]
    assert any(f["problem"] == "keyframe_interval" for f in findings)
    assert not any("plugin loaded" in line for line in lines)


def test_parse_cameras():
    cams = parse_cameras("# comment\nFront Yard | 192.168.1.50 | admin | ab|c\nBack | 192.168.1.51 | XYZ\n")
    assert [c.name for c in cams] == ["Front Yard", "Back"]
    assert cams[0].password == "ab|c" and cams[1].username == "admin" and cams[1].password == "XYZ"


async def test_collect_and_tools(hass: HomeAssistant, aioclient_mock, monkeypatch) -> None:
    monkeypatch.setenv("SUPERVISOR_TOKEN", "t")
    base = "http://supervisor"
    aioclient_mock.get(f"{base}/resolution/info", json={"data": {"issues": [], "suggestions": []}})
    aioclient_mock.get(f"{base}/supervisor/logs", text="all fine")
    aioclient_mock.get(
        f"{base}/addons",
        json={"data": {"addons": [{"slug": "09e60fb6_scrypted", "name": "Scrypted", "state": "started"}]}},
    )
    aioclient_mock.get(f"{base}/addons/09e60fb6_scrypted/logs/latest", text=LOG)

    collector = LogCollector(hass, CoreLogCapture(), SupervisorApi(async_get_clientsession(hass)))
    snap = await collector.collect(include_warnings=False, include_addons=True, include_host=False)
    assert snap.scrypted_slug == "09e60fb6_scrypted"
    info = snap.addons["09e60fb6_scrypted"]
    assert info["scrypted_findings"][0]["camera"] == "Front Yard"
    assert any(s.startswith("scrypted:wrong_video_codec") for s in snap.signatures())

    sent = []

    async def fake_request(self, query):
        sent.append(query)
        if "getConfig&name=Encode" in query:
            return ENCODE.replace("H.265", "H.264") if any("setConfig" in q for q in sent) else ENCODE
        if "SmartEncode" in query and "getConfig" in query:
            return "table.SmartEncode[0].Enable=true\n"
        return "OK"

    monkeypatch.setattr(DahuaCamera, "_request", fake_request)
    cams = parse_cameras("Front Yard | 192.168.1.50 | admin | SECRET1")

    ro = Toolset(hass, collector, "suggest", True, cameras=cams, scrypted_slug=snap.scrypted_slug)
    names = {t["name"] for t in ro.definitions()}
    assert {"camera_get_encode", "get_scrypted_logs", "list_cameras"} <= names
    assert "camera_set_encode" not in names
    out = await ro.execute("camera_get_encode", {"camera": "front"})
    assert "H.265" in out and "SECRET1" not in out and "250" in out
    out = await ro.execute("get_scrypted_logs", {"grep": "codec"})
    assert "h265" in out and "SECRET1" not in out

    rw = Toolset(hass, collector, "auto_safe", True, cameras=cams)
    out = await rw.execute(
        "camera_set_encode",
        {"camera": "Front Yard", "stream": "main", "compression": "H.264", "fps": 15, "gop": 60, "disable_smart_codec": True},
    )
    assert '"result": "OK"' in out, out
    set_q = [q for q in sent if q.startswith("action=setConfig&Encode")][0]
    assert "Encode[0].MainFormat[0].Video.Compression=H.264" in set_q
    assert "Encode[0].MainFormat[0].Video.GOP=60" in set_q
    assert "action=setConfig&SmartEncode[0].Enable=false" in sent
    assert rw.actions and "Front Yard" in rw.actions[0]
