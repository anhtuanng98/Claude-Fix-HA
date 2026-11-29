"""Claude Assistant conversation agent."""

from homeassistant.components import conversation
from homeassistant.setup import async_setup_component
from homeassistant.core import HomeAssistant, Context

from custom_components.claude_fix_ha.const import DOMAIN
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

API = "https://api.anthropic.com/v1/messages"


async def test_chat_with_tools(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get("https://api.anthropic.com/v1/models", json={"data": []})
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    await hass.config_entries.flow.async_configure(
        result["flow_id"], {"api_key": "k", "model": "claude-sonnet-5-5", "mode": "suggest", "language": "vi"}
    )
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.states.async_set("light.phong_khach", "unavailable", {"friendly_name": "Đèn phòng khách"})

    calls = []
    replies = [
        {"content": [{"type": "tool_use", "id": "t1", "name": "claude-assistant-tools__home_overview", "input": {"only_unavailable": True}}],
         "stop_reason": "tool_use", "usage": {}},
        {"content": [{"type": "text", "text": "Đèn phòng khách đang mất kết nối."}], "stop_reason": "end_turn", "usage": {}},
    ]

    async def side_effect(method, url, data):
        calls.append(data)
        return AiohttpClientMockResponse(method, url, json=replies[len(calls) - 1])

    aioclient_mock.post(API, side_effect=side_effect)
    agent_id = "conversation.claude_assistant"
    assert hass.states.get(agent_id) is not None
    res = await conversation.async_converse(hass, "thiết bị nào mất kết nối?", None, Context(), agent_id=agent_id)
    assert res.response.speech["plain"]["speech"] == "Đèn phòng khách đang mất kết nối."
    names = {t["name"].split("__")[-1] for t in calls[0]["tools"]}
    assert {"home_overview", "analyze_errors"} <= names
    tool_result = calls[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and "light.phong_khach" in tool_result["content"]
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_schema_fallback_without_library(monkeypatch) -> None:
    import builtins
    import voluptuous as vol
    from homeassistant.helpers import config_validation as cv
    from custom_components.claude_fix_ha.conversation import _convert

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "voluptuous_openapi":
            raise ModuleNotFoundError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    schema = vol.Schema({
        vol.Required("name"): cv.string,
        vol.Optional("area"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("brightness"): vol.Coerce(int),
        vol.Optional("mode"): vol.In(["a", "b"]),
        vol.Optional("only_unavailable", default=False): bool,
    })
    out = _convert(schema, None)
    assert out["type"] == "object" and out["required"] == ["name"]
    assert out["properties"]["name"] == {"type": "string"}
    assert out["properties"]["brightness"] == {"type": "integer"}
    assert out["properties"]["mode"] == {"enum": ["a", "b"]}
    assert out["properties"]["only_unavailable"] == {"type": "boolean"}
