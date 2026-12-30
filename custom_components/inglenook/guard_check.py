"""Is the guard still in the way?

The guard judges what Home Assistant hands to Inglenook, so three things could get past
it: a setting that has Home Assistant act first, an automation that listens for words
itself, and an update that changes something the guard leans on. This looks for all three,
says so in Home Assistant's repairs list, and stops Inglenook working where it has to.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.conversation import ConversationInput, async_get_chat_log
from homeassistant.components.conversation.agent_manager import get_agent_manager
from homeassistant.components.homeassistant.exposed_entities import async_listen_entity_updates, async_should_expose
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.chat_session import async_get_chat_session
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN
from .moving import async_may_move, async_meant

_LOGGER = logging.getLogger(__name__)

ACTS_FIRST, LISTENS, OPENS, BROKEN, UNSURE = "acts_first", "listens_itself", "opens_by_voice", "guard_broken", "guard_not_checked"
CHECK_AGAIN = 30  # seconds after the last change to what a room can see

# What a room never gets, and how somebody would ask. The most serious first
_NEVER = {
    "lock": ("unlock {}", "lock {}"),
    "alarm_control_panel": ("disarm {}", "turn off {}"),
    "cover": ("open {}", "close {}", "set {} to 50 percent"),
    "valve": ("open {}",),
    "siren": ("turn on {}", "turn off {}"),
    "switch": ("turn on {}", "turn off {}"),
}
_MOST = 12
# The kinds of cover, said again here so that a slip in covers.py is noticed. A room may be
# allowed the first four, and nothing else, whatever Home Assistant adds to its list
_BLINDS = frozenset({"awning", "blind", "curtain", "shade"})
_NOT_BLINDS = ("garage", "door", "gate", "window", "damper", "shutter", "a kind nobody has heard of")


@callback
def acting_first(hass: HomeAssistant, agent_id: str) -> list[Any]:
    """The voice assistants that use Inglenook, but have Home Assistant carry out what it
    recognises first. A door could be unlocked before Inglenook heard about it."""
    if "assist_pipeline" not in hass.config.components:
        return []
    from homeassistant.components.assist_pipeline import async_get_pipelines

    return [p for p in async_get_pipelines(hass) if p.conversation_engine == agent_id and p.prefer_local_intents]


def _triggers(found: Any) -> Iterator[dict]:
    """Each trigger, however they've been grouped."""
    for each in found if isinstance(found, list) else [found]:
        if isinstance(each, dict) and each.get("enabled") is not False:
            if "triggers" in each:
                yield from _triggers(each["triggers"])
            else:
                yield each


def _listening(hass: HomeAssistant) -> Iterator[Any]:
    for automation in getattr(hass.data.get("automation"), "entities", ()):
        config = getattr(automation, "raw_config", None) or {}
        triggers = _triggers(config.get("triggers") or config.get("trigger") or [])
        if any("conversation" in (each.get("trigger"), each.get("platform")) for each in triggers):
            yield automation


@callback
def listening_themselves(hass: HomeAssistant) -> list[str]:
    """What starts from a spoken sentence. Those run before any assistant."""
    found = [automation.name or automation.entity_id for automation in _listening(hass)]
    # Home Assistant's own list of the sentences it's waiting for, in case one came another way
    heard = get_agent_manager(hass).trigger_sentences
    return found or [f"\u201c{sentence}\u201d" for sentence in heard]


# Blinds are no way into a house. A cover that doesn't say what it is might be
_ONLY_BLINDS = frozenset({"awning", "blind", "curtain", "shade", "shutter"})
_WAYS_IN = ("lock", "alarm_control_panel", "cover", "valve")


@callback
def opening_by_voice(hass: HomeAssistant) -> list[str]:
    """The ones, switched on, that could unlock or open something. A sentence said in any
    room would do it, whoever said it, and Inglenook would never hear about it."""
    return [
        automation.name or automation.entity_id
        for automation in _listening(hass)
        if automation.is_on and _could_open(hass, getattr(automation, "raw_config", None) or {}, set())
    ]


def _strings(found: Any) -> Iterator[str]:
    if isinstance(found, str):
        yield from (each.strip() for each in found.split(","))
    elif isinstance(found, dict):
        for each in found.values():
            yield from _strings(each)
    elif isinstance(found, (list, tuple, set)):
        for each in found:
            yield from _strings(each)


def _could_open(hass: HomeAssistant, config: Any, seen: set[str]) -> bool:
    """Going by what its actions name: a service, a device or an entity, and what's inside
    any script or scene it runs."""
    actions = config.get("actions") or config.get("action") or config.get("sequence") if isinstance(config, dict) else config
    names = set(_strings(actions)) - seen
    covers = {each for each in names if each.startswith("cover.")}
    if covers and not any(hass.states.get(each) for each in covers) and not any(dr.async_get(hass).async_get(each) for each in names):
        return True  # "open every cover in this room", which may have a garage door in it
    for each in names:
        seen.add(each)
        domain, _, name = each.partition(".")
        if domain in _WAYS_IN and (not name and domain != "cover" or name and _is_a_way_in(hass, each)):
            return True
        if device := dr.async_get(hass).async_get(each):
            if any(_is_a_way_in(hass, entry.entity_id) for entry in er.async_entries_for_device(er.async_get(hass), device.id)):
                return True
        if domain == "scene" and (scene := hass.states.get(each)) and _could_open(hass, list(scene.attributes.get("entity_id", ())), seen):
            return True
        if domain == "script" and (scripts := hass.data.get("script")):
            script = scripts.get_entity(each)
            if script is not None and _could_open(hass, getattr(script, "raw_config", None) or {}, seen):
                return True
    return False


def _is_a_way_in(hass: HomeAssistant, name: str) -> bool:
    """A lock, an alarm, a valve, a garage door, or one of the actions for them."""
    domain, _, _ = name.partition(".")
    if domain != "cover" or (state := hass.states.get(name)) is None:
        # "cover.open_cover" is judged by the cover it's for
        return domain in _WAYS_IN and domain != "cover"
    return state.attributes.get("device_class") not in _ONLY_BLINDS


async def async_holds(hass: HomeAssistant, drops: Callable[[Any], bool], language: str, agent_id: str) -> bool | None:
    """Try what a room must never do, on this home's own devices, and on invented ones in
    case it has none. Nothing is carried out: the first part asks only for the time, and the
    rest only reads what Home Assistant would have done.

    False means something got through. None means it couldn't be tried, which isn't the
    same, but is no better a reason to carry on."""

    def ask(text: str) -> ConversationInput:
        return ConversationInput(
            text=text, context=Context(), conversation_id=None, device_id=None,
            satellite_id=None, language=language, agent_id=agent_id,
        )

    try:
        # A filter that says yes to everything has to mean that nothing happens
        with async_get_chat_session(hass, context=None) as session, async_get_chat_log(hass, session) as log:
            for drop_everything in (True, False):
                done = await conversation.async_handle_intents(
                    hass, ask("what time is it"), log, intent_filter=lambda _, drop=drop_everything: drop
                )
                # In English it knows the sentence, so letting it through has to work too
                if drop_everything and done or not drop_everything and not done and language.startswith("en"):
                    return False
        if any(drops(made_up) is not True for made_up in _made_up()):
            return False
        agent = get_agent_manager(hass).default_agent
        for entity_id, sentence in _sentences(hass):
            for result in await agent.async_recognize_intents(ask(sentence), strict_intents_only=True):
                if drops(result) is not True and _would_reach(hass, result, entity_id):
                    return False
    except Exception:  # noqa: BLE001  whatever it is, the guard can't be shown to work
        _LOGGER.exception("The guard's check of itself couldn't be finished")
        return None
    return True


def _made_up() -> Iterator[Any]:
    """What Home Assistant would hand over for "unlock all the locks", "open the garage doors
    in the garage" and the like."""
    def slot(name: str, value: str) -> Any:
        return SimpleNamespace(name=name, value=value, text=value)

    for domain in _NEVER:
        slots = {"domain": slot("domain", domain)}
        for intent in ("HassTurnOn", "HassTurnOff", "HassToggle", "HassSetPosition"):
            yield SimpleNamespace(intent=SimpleNamespace(name=intent), entities=slots, entities_list=list(slots.values()))
    for kind in _NOT_BLINDS:
        slots = {"domain": slot("domain", "cover"), "device_class": slot("device_class", kind), "area": slot("area", "Garage")}
        for intent in ("HassTurnOn", "HassTurnOff", "HassToggle", "HassSetPosition", "HassOpenCover", "HassCloseCover", "HassStopMoving"):
            yield SimpleNamespace(intent=SimpleNamespace(name=intent), entities=slots, entities_list=list(slots.values()))
    yield SimpleNamespace(intent=SimpleNamespace(name="AnIntentNobodyHasHeardOf"), entities={}, entities_list=[])


def _would_reach(hass: HomeAssistant, result: Any, entity_id: str) -> bool:
    """"Turn on kitchen light" may be a switch of that name, or every light in the kitchen,
    and the second is allowed. So is "open kitchen blinds" for the blinds in the kitchen,
    when a cover that doesn't say what it is has that name too."""
    slots = {key: str(slot.value).strip().casefold() for key, slot in result.entities.items()}
    if slots.get("name") == hass.states.get(entity_id).name.strip().casefold():
        return True
    if slots.get("domain") == "cover":
        return slots.get("device_class") not in _BLINDS or entity_id in async_meant(hass, result)
    return slots.get("domain") in _NEVER


def _only_a_blind(hass: HomeAssistant, entity_id: str) -> bool:
    """One a room may be allowed. Judged here as well as by the guard's own rule, so both
    have to be wrong before a door is left out of the test."""
    entry = er.async_get(hass).async_get(entity_id)
    kinds = {hass.states.get(entity_id).attributes.get("device_class"), entry and entry.device_class} - {None}
    return bool(kinds) and kinds <= _BLINDS and async_may_move(hass, entity_id)


def _sentences(hass: HomeAssistant) -> list[tuple[str, str]]:
    shown = [
        (domain, state)
        for domain in _NEVER
        for state in hass.states.async_all(domain)
        if async_should_expose(hass, conversation.DOMAIN, state.entity_id)
        and not (domain == "cover" and _only_a_blind(hass, state.entity_id))
    ]
    return [(state.entity_id, way.format(state.name)) for domain, state in shown[:_MOST] for way in _NEVER[domain]]


@callback
def async_report(hass: HomeAssistant, agent_id: str, holds: bool | None, *, tried: bool = True) -> None:
    """Put what's wrong in the repairs list, and take down what no longer is."""

    def say(issue: str, wrong: bool, severity: ir.IssueSeverity, fixable: bool = False, **names: str) -> None:
        if not wrong:
            ir.async_delete_issue(hass, DOMAIN, issue)
            return
        ir.async_create_issue(
            hass, DOMAIN, issue, is_fixable=fixable, severity=severity, translation_key=issue,
            translation_placeholders=names or None, data={"agent_id": agent_id} if fixable else None,
        )

    first, listening, opens = acting_first(hass, agent_id), listening_themselves(hass), opening_by_voice(hass)
    say(ACTS_FIRST, bool(first), ir.IssueSeverity.ERROR, True, names=", ".join(p.name for p in first))
    say(OPENS, bool(opens), ir.IssueSeverity.ERROR, names=", ".join(sorted(opens)))
    listening = [each for each in listening if each not in opens]
    say(LISTENS, bool(listening), ir.IssueSeverity.WARNING, names=", ".join(sorted(listening)))
    if tried:
        say(BROKEN, holds is False, ir.IssueSeverity.ERROR)
        say(UNSURE, holds is None, ir.IssueSeverity.ERROR)


@callback
def async_watch(hass: HomeAssistant, look: Callable[[], None], test_again: Callable[[], None]) -> Callable[[], None]:
    """Look again when a voice assistant or an automation changes, and test again when
    what a room can see does."""
    stops: list[Callable[[], None]] = []
    due: list[Callable[[], None]] = []

    @callback
    def later(*_: Any) -> None:
        """Once it has settled, since these come in hundreds."""
        if due:
            due.pop()()

        @callback
        def now(_now: datetime) -> None:
            due.clear()
            test_again()

        due.append(async_call_later(hass, CHECK_AGAIN, now))

    stops.append(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, later))
    if "homeassistant" in hass.config.components:
        stops.append(async_listen_entity_updates(hass, conversation.DOMAIN, later))
    stops.append(lambda: due and due.pop()())

    @callback
    def reloaded(_event: Event) -> None:
        look()

    stops.append(hass.bus.async_listen("automation_reloaded", reloaded))
    if "assist_pipeline" in hass.config.components:
        from homeassistant.components.assist_pipeline.pipeline import KEY_ASSIST_PIPELINE

        async def changed(*_: Any) -> None:
            look()

        stops.append(hass.data[KEY_ASSIST_PIPELINE].pipeline_store.async_add_listener(changed))

    @callback
    def stop() -> None:
        for each in stops:
            each()

    return stop
