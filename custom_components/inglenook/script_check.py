"""Reads what a script does before a phone may run it. The owner picked it by name, but a script
can be changed later, and a script can do anything.

So this starts from no, and only these get through:

- Asking a service on the home network for something: an integration that says it's a service, that
  works locally, and that has nothing in it that works the house, plays, or tells anybody anything.
- Waiting, choosing between steps, going round again, and handing back an answer.
- Working out words from what the phone sent and what a service answered, and from nothing else. A
  template can look up who's home or whether a door is locked, so one that uses any other name isn't
  let through. A list of words to refuse wouldn't do: "lo" and "ck" can be put together.

If any part of it can't be read, that's a no. What this can't see is what a service does with what
it's told.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import jinja2
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import TemplateEnvironment, is_template_string
from homeassistant.loader import IntegrationNotFound, async_get_integration
from jinja2 import filters, meta, nodes, tests

from .ability_rules import is_guarded
from .connectors import SCRIPTS_MAY_ASK

_TOP = frozenset({"alias", "description", "icon", "fields", "mode", "max", "max_exceeded", "sequence", "variables", "trace", "id", "category", "labels"})
_CALL = frozenset({"action", "service", "alias", "enabled", "continue_on_error", "response_variable", "data", "data_template", "metadata"})
_STEP = frozenset({"alias", "enabled", "continue_on_error", "response_variable", "variables", "delay", "stop", "error"})
_INSIDE = frozenset({"sequence", "then", "else", "default", "parallel"})
_ASKS = frozenset({"if", "conditions", "while", "until"})
_AIMED = frozenset({"entity_id", "device_id", "area_id", "floor_id", "label_id", "target"})
# Services that say they're a service and local, and do something else
_NEVER = frozenset({"rest_command", "shell_command", "python_script", "mqtt", "notify", "persistent_notification", "homeassistant", "script", "scene", "automation", "hassio", "backup", "webhook", "command_line", "debugpy", "rest"})
# An integration with any of these works something, plays something, watches somebody or tells them something
_WORKS_THE_HOUSE = ("alarm_control_panel", "camera", "climate", "cover", "device_tracker", "fan", "humidifier", "lawn_mower", "light", "lock", "media_player", "notify", "remote", "scene", "siren", "switch", "tts", "vacuum", "valve", "water_heater", "assist_satellite")

_PLAIN = frozenset({"range", "dict", "namespace", "loop", "repeat", "true", "false", "none", "True", "False", "None"})
# Those that take the name of another, which could be one of Home Assistant's own, are looked at by themselves
_FILTERS = frozenset(filters.FILTERS) - {"map", "select", "reject", "selectattr", "rejectattr"} | {"from_json", "to_json", "regex_replace", "regex_search", "regex_match", "ordinal", "slugify"}
_TESTS = frozenset(tests.TESTS)
_READS = jinja2.Environment(extensions=["jinja2.ext.loopcontrols", "jinja2.ext.do"])  # only to read with. Nothing is run by it
_READS.filters.update(dict.fromkeys(_FILTERS - _READS.filters.keys(), str))

_HOUSE, _UNREADABLE, _GUARDED, _LOOKS, _OTHER = (
    "it's aimed at something in the house", "it can't be read", "it has to do with a way in, an alarm or a camera", "it looks up something about your home", "it does something a phone can't be let do like this",
)


class _No(Exception):
    pass


async def why_not(hass: HomeAssistant, config: Mapping[str, Any]) -> str | None:
    """None if it may be run."""
    if not isinstance(config.get("sequence"), list) or not config["sequence"] or config.keys() - _TOP:
        return _UNREADABLE
    doing = {key: config[key] for key in ("variables", "sequence") if key in config}
    if any(map(is_guarded, _words(doing))):
        return _GUARDED
    try:
        # A name of Home Assistant's own isn't the script's, even if it has a box called that: left empty, it'd be the other
        known = (set(config.get("fields") or ()) | set(_names(doing))) - TemplateEnvironment(hass).globals.keys() | _PLAIN
        for each in _words(doing):
            _template(each, known)
        await _steps(hass, config["sequence"], 0)
    except _No as no:
        return str(no)
    return None


# --- its steps -----------------------------------------------------------------------

async def _steps(hass: HomeAssistant, steps: Any, deep: int) -> None:
    if deep > 6:
        raise _No("there's too much inside it")
    for step in steps if isinstance(steps, list) else [steps]:
        if not isinstance(step, Mapping):
            raise _No(_UNREADABLE)
        await _step(hass, step, deep)


async def _step(hass: HomeAssistant, step: Mapping[str, Any], deep: int) -> None:
    if (called := step.get("action", step.get("service"))) is not None:
        return await _call(hass, called, step)
    if "condition" in step:
        return _condition(step)
    for key, inside in step.items():
        if key == "choose":
            for each in inside if isinstance(inside, list) else [inside]:
                if not isinstance(each, Mapping) or each.keys() - {"conditions", "sequence", "alias"}:
                    raise _No(_UNREADABLE)
                _condition(each.get("conditions", []))
                await _steps(hass, each.get("sequence"), deep + 1)
        elif key == "repeat":
            if not isinstance(inside, Mapping) or inside.keys() - {"count", "for_each", "while", "until", "sequence"}:
                raise _No(_UNREADABLE)
            for ask in ("while", "until"):
                _condition(inside.get(ask, []))
            await _steps(hass, inside.get("sequence"), deep + 1)
        elif key in _INSIDE:
            await _steps(hass, inside, deep + 1)
        elif key in _ASKS:
            _condition(inside)
        elif key not in _STEP:
            raise _No(_OTHER)
    return None


def _condition(asks: Any) -> None:
    """Only one that's worked out from the script's own words. Any other kind looks at the house."""
    for each in asks if isinstance(asks, list) else [asks]:
        if isinstance(each, str) and is_template_string(each) or isinstance(each, bool):
            continue
        if not isinstance(each, Mapping):
            raise _No(_LOOKS)
        kind = each.get("condition")
        if kind in ("and", "or", "not") and not each.keys() - {"condition", "conditions", "alias", "enabled"}:
            _condition(each.get("conditions"))
        elif kind != "template" or each.keys() - {"condition", "value_template", "alias", "enabled"}:
            raise _No(_LOOKS)


async def _call(hass: HomeAssistant, called: Any, step: Mapping[str, Any]) -> None:
    if not isinstance(called, str) or is_template_string(called) or called.count(".") != 1:
        raise _No("what it does is worked out as it goes")
    sent = [step[key] for key in ("data", "data_template") if step.get(key) is not None]
    if step.keys() - _CALL or not all(isinstance(each, Mapping) for each in sent) or (keys := _keys(sent)) & _AIMED:
        raise _No(_HOUSE)
    if any(is_template_string(each) for each in keys):
        raise _No("what it does is worked out as it goes")
    domain = called.partition(".")[0]
    try:
        integration = await async_get_integration(hass, domain)
    except IntegrationNotFound:
        raise _No("it uses something that isn't here") from None
    kind = integration.manifest.get("integration_type")
    if domain in _NEVER or kind != "service" and domain not in SCRIPTS_MAY_ASK or not (integration.iot_class or "").startswith("local_") or integration.platforms_exists(_WORKS_THE_HOUSE):
        raise _No(_OTHER)


# --- its words ------------------------------------------------------------------------

def _template(words: str, known: set[str]) -> None:
    if not is_template_string(words):
        return
    try:
        read = _READS.parse(words)
    except jinja2.TemplateError:
        raise _No(_UNREADABLE) from None
    if any(read.find_all((nodes.Include, nodes.Import, nodes.FromImport, nodes.Extends))):
        raise _No(_LOOKS)
    for each in read.find_all(nodes.Test):
        if each.name not in _TESTS:
            raise _No(_LOOKS)
    for each in read.find_all(nodes.Filter):
        rest = each.args[1:] if each.name in ("selectattr", "rejectattr") else each.args
        fine = each.name in _FILTERS or each.name == "map" and not each.args and not each.dyn_args and not each.dyn_kwargs or each.name in ("select", "reject", "selectattr", "rejectattr") and not each.dyn_args and (
            not rest or isinstance(rest[0], nodes.Const) and rest[0].value in _TESTS
        )
        if not fine:
            raise _No(_LOOKS)
    if meta.find_undeclared_variables(read) - known:  # last, since it wants every filter to be one it knows
        raise _No(_LOOKS)


def _names(data: Any) -> Iterable[str]:
    """What it calls things itself: its variables, and what a service answered."""
    if isinstance(data, Mapping):
        if isinstance(its := data.get("variables"), Mapping):
            yield from map(str, its)
        if isinstance(its := data.get("response_variable"), str):
            yield its
        for each in data.values():
            yield from _names(each)
    elif isinstance(data, list | tuple):
        for each in data:
            yield from _names(each)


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
