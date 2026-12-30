"""An alarm that needs a code, which is 1234. Until that's typed into Home Assistant's own
settings for it, a linked phone isn't offered anything it can do."""
from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity, AlarmControlPanelEntityFeature as Can, AlarmControlPanelState as Is, CodeFormat,
)
from homeassistant.exceptions import HomeAssistantError

from . import put_in

CODE = "1234"


class Pretend(AlarmControlPanelEntity):
    _attr_should_poll = False
    _attr_name, _attr_unique_id = "House alarm", "pretend_alarm"
    _attr_supported_features = Can.ARM_HOME | Can.ARM_AWAY
    _attr_code_format, _attr_code_arm_required = CodeFormat.NUMBER, True
    _attr_alarm_state = Is.DISARMED

    async def async_added_to_hass(self):
        put_in(self.hass, self, "Hall")

    def _go(self, code, to):
        if code != CODE:
            raise HomeAssistantError("That isn't the code")
        self._attr_alarm_state = to
        self.async_write_ha_state()

    async def async_alarm_disarm(self, code=None):
        self._go(code, Is.DISARMED)

    async def async_alarm_arm_home(self, code=None):
        self._go(code, Is.ARMED_HOME)

    async def async_alarm_arm_away(self, code=None):
        self._go(code, Is.ARMED_AWAY)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Pretend()])
