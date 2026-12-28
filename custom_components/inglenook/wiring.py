"""Is everything pointed at Inglenook?

A speaker answers with whichever voice assistant it has been given. One that still has
Home Assistant's own, or a cloud one, has none of the rules here, and sounds much the same.
So the owner is told, in the repairs list, about any that isn't using this one, and about a
voice that isn't at home.
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .aloud import speakers
from .const import DOMAIN
from .voice import is_local

NOT_CHOSEN, ELSEWHERE, CLOUD_VOICE = "not_chosen", "speaker_elsewhere", "cloud_voice"


async def async_check(hass: HomeAssistant, agent_id: str) -> None:
    if "assist_pipeline" not in hass.config.components:
        return
    from homeassistant.components.assist_pipeline import async_get_pipelines

    every = list(async_get_pipelines(hass))
    ours = [each for each in every if each.conversation_engine == agent_id]
    cloud = [
        each.name for each in ours
        if not all([await is_local(hass, engine) for engine in (each.stt_engine, each.tts_engine) if engine])
    ]
    elsewhere = _elsewhere(hass, agent_id) if ours else []
    for issue, wrong, names in (
        (NOT_CHOSEN, not ours, None),
        (ELSEWHERE, bool(elsewhere), {"names": ", ".join(elsewhere)}),
        (CLOUD_VOICE, bool(cloud), {"names": ", ".join(cloud)}),
    ):
        if wrong:
            ir.async_create_issue(
                hass, DOMAIN, issue, is_fixable=False, translation_key=issue, translation_placeholders=names,
                severity=ir.IssueSeverity.ERROR if issue == CLOUD_VOICE else ir.IssueSeverity.WARNING,
            )
        else:
            ir.async_delete_issue(hass, DOMAIN, issue)


def _elsewhere(hass: HomeAssistant, agent_id: str) -> list[str]:
    """The speakers whose voice assistant is somebody else, by name."""
    from homeassistant.components.assist_pipeline import async_get_pipeline, async_get_pipelines

    registry, preferred = er.async_get(hass), async_get_pipeline(hass)
    by_name = {each.name: each for each in async_get_pipelines(hass)}
    found = []
    for speaker in speakers(hass):
        entry = registry.async_get(speaker.entity_id)
        beside = er.async_entries_for_device(registry, entry.device_id) if entry and entry.device_id else ()
        picked = next(
            (state.state for each in beside if each.domain == "select" and each.translation_key == "pipeline" and (state := hass.states.get(each.entity_id))),
            "preferred",
        )
        if by_name.get(picked, preferred).conversation_engine != agent_id:
            found.append(hass.states.get(speaker.entity_id).name)
    return sorted(found)
