"""One tap in Home Assistant's repairs list to put a voice assistant right."""
from __future__ import annotations

from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
from homeassistant.core import HomeAssistant

from .guard_check import acting_first


class StopActingFirst(ConfirmRepairFlow):
    """Switch off "Prefer handling commands locally" where Inglenook is used."""

    def __init__(self, agent_id: str) -> None:
        self._agent_id = agent_id

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            from homeassistant.components.assist_pipeline import async_update_pipeline

            for pipeline in acting_first(self.hass, self._agent_id):
                await async_update_pipeline(self.hass, pipeline, prefer_local_intents=False)
        return await super().async_step_confirm(user_input)


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str, data: dict | None) -> RepairsFlow:
    return StopActingFirst((data or {}).get("agent_id", ""))
