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
