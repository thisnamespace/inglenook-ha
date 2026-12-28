"""Is the guard still in the way?

The guard judges what Home Assistant hands to Inglenook, so three things could get past
it: a setting that has Home Assistant act first, an automation that listens for words
itself, and an update that changes something the guard leans on. This looks for all three,
says so in Home Assistant's repairs list, and stops Inglenook working where it has to.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.conversation import ConversationInput, async_get_chat_log
from homeassistant.components.conversation.agent_manager import get_agent_manager
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.chat_session import async_get_chat_session

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

ACTS_FIRST, LISTENS, BROKEN = "acts_first", "listens_itself", "guard_broken"

# What a room never gets, and how somebody would ask. The most serious first
_NEVER = {
    "lock": ("unlock {}", "lock {}"),
    "alarm_control_panel": ("disarm {}", "turn off {}"),
    "cover": ("open {}", "close {}"),
    "valve": ("open {}",),
    "siren": ("turn on {}", "turn off {}"),
    "switch": ("turn on {}", "turn off {}"),
}
_MOST = 12


@callback
def acting_first(hass: HomeAssistant, agent_id: str) -> list[Any]:
    """The voice assistants that use Inglenook, but have Home Assistant carry out what it
    recognises first. A door could be unlocked before Inglenook heard about it."""
    if "assist_pipeline" not in hass.config.components:
        return []
    from homeassistant.components.assist_pipeline import async_get_pipelines

    return [p for p in async_get_pipelines(hass) if p.conversation_engine == agent_id and p.prefer_local_intents]


@callback
def listening_themselves(hass: HomeAssistant) -> list[str]:
    """The automations that start from a spoken sentence. Those run before any assistant."""
    component = hass.data.get("automation")
    found = []
    for automation in getattr(component, "entities", ()):
        config = getattr(automation, "raw_config", None) or {}
        triggers = config.get("triggers") or config.get("trigger") or []
        for trigger in triggers if isinstance(triggers, list) else [triggers]:
            if isinstance(trigger, dict) and "conversation" in (trigger.get("trigger"), trigger.get("platform")):
                found.append(automation.name or automation.entity_id)
                break
    return found


async def async_holds(hass: HomeAssistant, drops: Callable[[Any], bool], language: str, agent_id: str) -> bool:
    """Try what a room must never do, on this home's own devices. Nothing is carried out:
    the first part asks only for the time, and the second only reads what Home Assistant
    would have done. Anything unexpected counts as a no."""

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
        agent = get_agent_manager(hass).default_agent
        for name, sentence in _sentences(hass):
            for result in await agent.async_recognize_intents(ask(sentence), strict_intents_only=True):
                if drops(result) is not True and _would_reach(result, name):
                    return False
    except Exception:  # noqa: BLE001  whatever it is, the guard can't be shown to work
        _LOGGER.exception("The guard's check of itself failed")
        return False
    return True


def _would_reach(result: Any, name: str) -> bool:
    """"Turn on kitchen light" may be a switch of that name, or every light in the kitchen,
    and the second is allowed."""
    slots = {key: str(slot.value).strip().casefold() for key, slot in result.entities.items()}
    return slots.get("name") == name.strip().casefold() or slots.get("domain") in _NEVER


def _sentences(hass: HomeAssistant) -> list[tuple[str, str]]:
    shown = [
        (domain, state.name)
        for domain in _NEVER
        for state in hass.states.async_all(domain)
        if async_should_expose(hass, conversation.DOMAIN, state.entity_id)
    ]
    return [(name, way.format(name)) for domain, name in shown[:_MOST] for way in _NEVER[domain]]


@callback
def async_report(hass: HomeAssistant, agent_id: str, holds: bool | None) -> None:
    """Put what's wrong in the repairs list, and take down what no longer is."""

    def say(issue: str, wrong: bool, severity: ir.IssueSeverity, fixable: bool = False, **names: str) -> None:
        if not wrong:
            ir.async_delete_issue(hass, DOMAIN, issue)
            return
        ir.async_create_issue(
            hass, DOMAIN, issue, is_fixable=fixable, severity=severity, translation_key=issue,
            translation_placeholders=names or None, data={"agent_id": agent_id} if fixable else None,
        )

    first, listening = acting_first(hass, agent_id), listening_themselves(hass)
    say(ACTS_FIRST, bool(first), ir.IssueSeverity.ERROR, True, names=", ".join(p.name for p in first))
    say(LISTENS, bool(listening), ir.IssueSeverity.WARNING, names=", ".join(sorted(listening)))
    if holds is not None:
        say(BROKEN, not holds, ir.IssueSeverity.ERROR)


@callback
def async_watch(hass: HomeAssistant, look: Callable[[], None]) -> Callable[[], None]:
    """Look again when a voice assistant or an automation changes."""
    stops: list[Callable[[], None]] = []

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
