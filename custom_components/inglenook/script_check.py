"""Reads what a script does before a phone may run it. The owner picked it by name, but a script
can be changed later, and a script can do anything.

So only some steps are let through: asking a service on the home network for something, waiting,
choosing between steps, and handing back an answer. One that works a thing in the house, calls
another script, sends a message or runs a command isn't offered. Lights and the rest have a way
of their own on the phone, and so has a lock. If any part of it can't be read, that's a no.

What it can't see is what a service does with what it's told.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import is_template_string
from homeassistant.loader import IntegrationNotFound, async_get_integration

from .ability_rules import is_guarded

# What a step may have in it, beside the one that says what it is
_FINE = frozenset({"alias", "enabled", "continue_on_error", "response_variable", "data", "data_template", "metadata"})
_STEPS = frozenset({"variables", "delay", "stop", "wait_template", "timeout", "continue_on_timeout", "error"})
_INSIDE = frozenset({"sequence", "then", "else", "default", "parallel"})
_ASKS = frozenset({"if", "conditions", "condition", "value_template", "while", "until", "count", "for_each"})
_NEVER = frozenset({"rest_command", "shell_command", "python_script", "mqtt", "notify", "persistent_notification", "homeassistant", "script", "scene", "automation", "hassio", "backup", "webhook", "conversation", "tts", "ai_task", "assist_pipeline", "command_line", "frontend", "logger", "recorder", "system_log"})


async def why_not(hass: HomeAssistant, config: Mapping[str, Any]) -> str | None:
    """None if it may be run."""
    if "use_blueprint" in config or not isinstance(config.get("sequence"), list) or not config["sequence"]:
        return "it can't be read"
    if any(map(is_guarded, _words(config["sequence"]))):  # one that only looks at a lock counts too
        return "it has to do with a way in, an alarm or a camera"
    return await _steps(hass, config["sequence"], 0)


async def _steps(hass: HomeAssistant, steps: Any, deep: int) -> str | None:
    if deep > 6:
        return "there's too much inside it"
    for step in steps if isinstance(steps, list) else [steps]:
        if not isinstance(step, Mapping):
            return "one of its steps can't be read"
        if why := await _step(hass, step, deep):
            return why
    return None


async def _step(hass: HomeAssistant, step: Mapping[str, Any], deep: int) -> str | None:
    called = step.get("action", step.get("service"))
    if called is not None:
        if step.keys() - _FINE - {"action", "service"}:
            return "it's aimed at something in the house"  # a target, an entity, a device or a room
        return await _call(hass, called, step)
    for key, inside in step.items():
        if key == "choose":
            for each in inside if isinstance(inside, list) else [inside]:
                if not isinstance(each, Mapping) or each.keys() - {"conditions", "sequence", "alias"} or (why := await _steps(hass, each.get("sequence"), deep + 1)):
                    return why if isinstance(each, Mapping) and not each.keys() - {"conditions", "sequence", "alias"} else "one of its steps can't be read"
        elif key == "repeat":
            if not isinstance(inside, Mapping) or inside.keys() - _INSIDE - _ASKS:
                return "one of its steps can't be read"
            if why := await _steps(hass, inside.get("sequence"), deep + 1):
                return why
        elif key in _INSIDE:
            if why := await _steps(hass, inside, deep + 1):
                return why
        elif key not in _FINE and key not in _STEPS and key not in _ASKS:
            return "it does something a phone can't be let do like this"
    return None


async def _call(hass: HomeAssistant, called: Any, step: Mapping[str, Any]) -> str | None:
    if not isinstance(called, str) or is_template_string(called) or called.count(".") != 1:
        return "what it does is worked out as it goes"
    domain, _, _service = called.partition(".")
    try:
        integration = await async_get_integration(hass, domain)
    except IntegrationNotFound:
        return "it uses something that isn't here"
    if domain in _NEVER or integration.manifest.get("integration_type") not in (None, "service") or not (integration.iot_class or "").startswith("local_"):
        return "it does something a phone can't be let do like this"
    if _keys([step.get("data"), step.get("data_template")]) & {"entity_id", "device_id", "area_id", "floor_id", "label_id"}:
        return "it's aimed at something in the house"
    return None


def _words(data: Any) -> list[str]:
    if isinstance(data, Mapping):
        return [word for key, value in data.items() for word in (str(key), *_words(value))]
    if isinstance(data, list | tuple):
        return [word for each in data for word in _words(each)]
    return [data] if isinstance(data, str) else []


def _keys(data: Any) -> set[str]:
    if isinstance(data, Mapping):
        return {str(key) for key in data} | {key for value in data.values() for key in _keys(value)}
    return {key for each in data for key in _keys(each)} if isinstance(data, list | tuple) else set()
