"""There's nothing to choose. The line in configuration.yaml is enough."""
from homeassistant.config_entries import ConfigFlow

from . import DOMAIN


class PretendHomeFlow(ConfigFlow, domain=DOMAIN):
    async def async_step_import(self, _data):
        return self.async_create_entry(title="Pretend home", data={})

    async def async_step_user(self, _typed=None):
        return self.async_create_entry(title="Pretend home", data={})
