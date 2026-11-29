"""Claude Assistant conversation agent: chat / voice commands that control Home Assistant."""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

import voluptuous as vol

from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, llm
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util
from homeassistant.util.json import JsonObjectType

from . import ClaudeFixConfigEntry
from .const import DOMAIN, NAME
from .entity import ClaudeFixEntity

_LOGGER = logging.getLogger(__name__)

ASSISTANT_API_ID = f"{DOMAIN}_tools"
MAX_TOOL_ROUNDS = 10

PROMPT = (
    "You are Claude Assistant, the smart-home assistant built into this Home Assistant. "
    "Answer in the user's language (Vietnamese by default), short and friendly. "
    "Use the tools to control devices and to read states – never pretend an action happened. "
    "For problems or errors use analyze_errors. Before anything destructive, ask the user to confirm."
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ClaudeFixConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ClaudeAssistantAgent(entry.runtime_data)])


# ---------------------------------------------------------------- extra tools
class AnalyzeErrorsTool(llm.Tool):
    name = "analyze_errors"
    description = (
        "Run Claude Assistant's error analysis of Home Assistant (core, integrations, add-ons incl. "
        "Scrypted, Supervisor) and return the diagnosis / fixes. Optional question to focus on."
    )
    parameters = vol.Schema({vol.Optional("question"): str})

    def __init__(self, analyzer) -> None:
        self.analyzer = analyzer

    async def async_call(self, hass, tool_input, llm_context) -> JsonObjectType:
        r = await self.analyzer.async_analyze(force=True, question=tool_input.tool_args.get("question"))
        return {
            "status": r.get("status"),
            "summary": r.get("summary") or r.get("error"),
            "issues": [
                {k: i.get(k) for k in ("title", "severity", "component", "cause", "fix_steps", "status")}
                for i in r.get("issues", [])
            ],
            "actions": r.get("actions", []),
        }


class HomeOverviewTool(llm.Tool):
    name = "home_overview"
    description = (
        "Overview of the home: areas (rooms) with their devices, and entities that are unavailable "
        "or unknown (with how many days). Use for questions about rooms, devices and broken devices."
    )
    parameters = vol.Schema({vol.Optional("only_unavailable", default=False): bool})

    async def async_call(self, hass, tool_input, llm_context) -> JsonObjectType:
        areas = {a.id: a.name for a in ar.async_get(hass).async_list_areas()}
        dev_reg = dr.async_get(hass)
        rooms: dict[str, list[str]] = {}
        for d in dev_reg.devices.values():
            if d.entry_type is None:
                rooms.setdefault(areas.get(d.area_id or "", "(chưa gán phòng)"), []).append(d.name_by_user or d.name or "?")
        now = dt_util.utcnow()
        bad = []
        for s in hass.states.async_all():
            if s.state in ("unavailable", "unknown"):
                bad.append({"entity_id": s.entity_id, "name": s.name, "state": s.state,
                            "days": (now - s.last_changed).days})
        bad.sort(key=lambda x: -x["days"])
        out: dict[str, Any] = {"unavailable": bad[:100], "unavailable_total": len(bad)}
        if not tool_input.tool_args.get("only_unavailable"):
            out["rooms"] = rooms
        return out


class AssistantToolsAPI(llm.API):
    """Extra tools only Claude Assistant provides."""

    def __init__(self, hass: HomeAssistant, analyzer) -> None:
        super().__init__(hass=hass, id=ASSISTANT_API_ID, name=f"{NAME} tools")
        self.analyzer = analyzer

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        return llm.APIInstance(
            api=self,
            api_prompt="Extra tools: analyze_errors (diagnose/fix Home Assistant problems), home_overview.",
            llm_context=llm_context,
            tools=[AnalyzeErrorsTool(self.analyzer), HomeOverviewTool()],
        )


# ------------------------------------------------------------- conversion
_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}


def _convert_value(v: Any, serializer: Any = None) -> dict[str, Any]:
    """Best-effort voluptuous -> JSON schema (no external library needed)."""
    if serializer is not None:
        try:
            out = serializer(v)
            if isinstance(out, dict) and out:
                return out
        except Exception:  # noqa: BLE001
            pass
    if isinstance(v, vol.Schema):
        return _convert_value(v.schema, serializer)
    if isinstance(v, dict):
        props: dict[str, Any] = {}
        required: list[str] = []
        for key, val in v.items():
            name = str(getattr(key, "schema", key))
            props[name] = _convert_value(val, serializer)
            desc = getattr(key, "description", None)
            if isinstance(desc, str):
                props[name]["description"] = desc
            if isinstance(key, vol.Required):
                required.append(name)
        schema: dict[str, Any] = {"type": "object", "properties": props}
        if required:
            schema["required"] = required
        return schema
    if isinstance(v, list):
        return {"type": "array", "items": _convert_value(v[0], serializer) if v else {}}
    if isinstance(v, vol.In):
        container = v.container
        return {"enum": list(container.keys() if isinstance(container, dict) else container)}
    if isinstance(v, vol.Coerce):
        return {"type": _TYPES.get(v.type, "string")}
    if isinstance(v, (vol.All, vol.Any)):
        for item in v.validators:
            out = _convert_value(item, serializer)
            if out:
                return out
        return {}
    if isinstance(v, type) and v in _TYPES:
        return {"type": _TYPES[v]}
    name = getattr(v, "__name__", "")
    if name in ("string", "entity_id", "slug"):
        return {"type": "string"}
    if name in ("ensure_list", "entity_ids"):
        return {"type": "array", "items": {"type": "string"}}
    if name in ("boolean",):
        return {"type": "boolean"}
    if name in ("positive_int", "positive_float", "small_float"):
        return {"type": "number"}
    return {}


def _convert(schema: Any, serializer: Any) -> dict[str, Any]:
    try:  # use HA's converter when the library is available
        from voluptuous_openapi import convert  # noqa: PLC0415

        return convert(schema, custom_serializer=serializer)
    except Exception:  # noqa: BLE001 - library missing (HA 2026.11+) or unsupported validator
        out = _convert_value(schema, serializer)
        return out if out.get("type") == "object" else {"type": "object", "properties": {}}


def _tool_schema(tool: llm.Tool, serializer: Any) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": tool.description or tool.name,
        "input_schema": _convert(tool.parameters, serializer),
    }


def _to_messages(content: list[Any]) -> list[dict[str, Any]]:
    """Chat log -> Anthropic messages (merging consecutive same-role blocks)."""
    messages: list[dict[str, Any]] = []

    def add(role: str, blocks: list[dict[str, Any]]) -> None:
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"].extend(blocks)
        else:
            messages.append({"role": role, "content": blocks})

    for c in content:
        if isinstance(c, conversation.SystemContent):
            continue
        if isinstance(c, conversation.UserContent):
            add("user", [{"type": "text", "text": c.content}])
        elif isinstance(c, conversation.AssistantContent):
            blocks: list[dict[str, Any]] = []
            if c.content:
                blocks.append({"type": "text", "text": c.content})
            for call in c.tool_calls or []:
                blocks.append({"type": "tool_use", "id": call.id, "name": call.tool_name, "input": call.tool_args})
            if blocks:
                add("assistant", blocks)
        elif isinstance(c, conversation.ToolResultContent):
            add(
                "user",
                [{"type": "tool_result", "tool_use_id": c.tool_call_id,
                  "content": json.dumps(c.tool_result, ensure_ascii=False, default=str)[:12000]}],
            )
    return messages


class ClaudeAssistantAgent(ClaudeFixEntity, conversation.ConversationEntity):
    """Conversation entity backed by Claude."""

    _attr_supports_streaming = False
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, analyzer) -> None:
        super().__init__(analyzer, "assistant")
        self._attr_name = None  # use device name: "Claude Assistant"

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(llm.async_register_api(self.hass, AssistantToolsAPI(self.hass, self.analyzer)))

    async def _async_handle_message(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        try:
            await chat_log.async_provide_llm_data(
                user_input.as_llm_context(DOMAIN),
                [llm.LLM_API_ASSIST, ASSISTANT_API_ID],
                PROMPT,
                user_input.extra_system_prompt,
            )
        except conversation.ConverseError as err:
            return err.as_conversation_result()

        api = chat_log.llm_api
        tools = [_tool_schema(t, api.custom_serializer) for t in api.tools] if api else None
        system = "\n\n".join(c.content for c in chat_log.content if isinstance(c, conversation.SystemContent))

        for _ in range(MAX_TOOL_ROUNDS):
            resp = await self.analyzer.client.messages(system, _to_messages(chat_log.content), tools)
            text = "\n".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text").strip()
            calls = [
                llm.ToolInput(id=b["id"], tool_name=b["name"], tool_args=b.get("input") or {})
                for b in resp.get("content", [])
                if b.get("type") == "tool_use"
            ]
            async for _result in chat_log.async_add_assistant_content(
                conversation.AssistantContent(
                    agent_id=user_input.agent_id, content=text or None, tool_calls=calls or None
                )
            ):
                pass
            if not chat_log.unresponded_tool_results:
                break
        return conversation.async_get_result_from_chat_log(user_input, chat_log)
