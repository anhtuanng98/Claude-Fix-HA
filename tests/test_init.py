"""End-to-end test with a mocked Claude API."""

import logging


from homeassistant.setup import async_setup_component
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.claude_fix_ha.const import DOMAIN
from custom_components.claude_fix_ha.util import redact

API = "https://api.anthropic.com/v1/messages"


def _resp(content, stop="tool_use"):
    return {"content": content, "stop_reason": stop, "usage": {"input_tokens": 100, "output_tokens": 50}}


async def test_flow_and_analyze(hass: HomeAssistant, aioclient_mock, tmp_path) -> None:
    aioclient_mock.get("https://api.anthropic.com/v1/models", json={"data": []})
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5", "mode": "auto_safe", "language": "vi"},
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]

    # produce an error from a fake integration
    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("homeassistant.components.mqtt").exception(
            "Failed to connect token=abcdef123 to broker"
        )
    ir.async_create_issue(hass, "demo", "bad", is_fixable=False, severity=ir.IssueSeverity.ERROR, translation_key="x")

    analyzer = entry.runtime_data
    fp = analyzer.collector.capture.entries(False)[0].fp

    calls = []
    responses = [
        _resp([{"type": "tool_use", "id": "t1", "name": "get_core_log_entry", "input": {"id": fp}}]),
        _resp([{"type": "tool_use", "id": "t2", "name": "read_config_file", "input": {"path": "secrets.yaml"}}]),
        _resp(
            [
                {
                    "type": "tool_use",
                    "id": "t3",
                    "name": "submit_report",
                    "input": {
                        "summary": "MQTT lỗi kết nối",
                        "issues": [
                            {
                                "title": "MQTT không kết nối",
                                "severity": "error",
                                "component": "integration: mqtt",
                                "cause": "Broker tắt",
                                "fix_steps": ["Bật add-on Mosquitto"],
                                "status": "needs_user",
                            }
                        ],
                    },
                }
            ]
        ),
    ]

    async def side_effect(method, url, data):
        calls.append(data)
        from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

        return AiohttpClientMockResponse(method, url, json=responses[len(calls) - 1])

    aioclient_mock.post(API, side_effect=side_effect)

    res = await hass.services.async_call(DOMAIN, "analyze", {}, blocking=True, return_response=True)
    assert res["status"] == "ok", res
    assert res["issues"][0]["title"] == "MQTT không kết nối"
    assert len(calls) == 3
    first_prompt = calls[0]["messages"][0]["content"]
    assert "homeassistant.components.mqtt" in first_prompt
    assert "abcdef123" not in first_prompt  # redacted
    assert "demo" in first_prompt  # repair issue
    tool_names = {t["name"] for t in calls[0]["tools"]}
    assert "reload_config_entry" in tool_names and "write_config_file" not in tool_names
    # secrets.yaml must be refused
    results = [
        b["content"]
        for m in calls[-1]["messages"]
        if m["role"] == "user" and isinstance(m["content"], list)
        for b in m["content"]
        if b.get("type") == "tool_result"
    ]
    assert "boom" in results[0]  # full traceback returned
    assert "private" in results[1]

    state = hass.states.get("sensor.claude_assistant_last_analysis")
    assert state is not None and state.attributes["issue_count"] == 1
    # second scheduled run: nothing new -> no API call
    res2 = await analyzer.async_analyze(force=False)
    assert res2["status"] == "no_new_errors"
    assert len(calls) == 3

    assert await hass.config_entries.async_unload(entry.entry_id)


def test_redact():
    s = redact('password: hunter2 url=http://u:p@host/x Bearer abc.def mail a@b.com /usr/src/homeassistant/homeassistant/components/mqtt/client_very_long_name.py')
    assert "hunter2" not in s and "u:p@" not in s and "a@b.com" not in s
    assert "components/mqtt/client_very_long_name.py" in s


async def test_options_flow(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get("https://api.anthropic.com/v1/models", json={"data": []})
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"api_key": "k", "model": "claude-sonnet-5-5", "mode": "suggest", "language": "vi"},
    )
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "model": "claude-haiku-5-5", "mode": "auto_safe", "language": "vi", "scan_interval": 0,
            "include_warnings": False, "include_addons": True, "include_host": False,
            "redact": True, "notify": True, "max_turns": 10,
            "cameras": "Front Yard | 192.168.1.50 | admin | X",
        },
    )
    assert flow["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.options["cameras"].startswith("Front Yard")
    assert entry.runtime_data.client.model == "claude-haiku-5-5"
    assert await hass.config_entries.async_unload(entry.entry_id)
