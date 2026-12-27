"""Config and options flow for Inglenook.

The API key is entered once at setup. The heating band and the daily limit on
general questions are set later in options; while either end of the band is unset,
heating stays off voice. Nothing here is committed to
the repo: Home Assistant stores the entry on the machine.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import (
    CONF_API_KEY,
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    CONF_DAILY_LIMIT,
    DEFAULT_DAILY_LIMIT,
    DOMAIN,
)
from .place_rule import valid_band


class InglenookConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up Inglenook with the family's own API key."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="Inglenook", data={CONF_API_KEY: user_input[CONF_API_KEY]}
            )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): str}),
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return InglenookOptionsFlow()


class InglenookOptionsFlow(config_entries.OptionsFlow):
    """The heating band (blank keeps heating off voice) and the daily limit."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            low, high = user_input.get(CONF_CLIMATE_MIN), user_input.get(CONF_CLIMATE_MAX)
            if (low is None and high is None) or valid_band(low, high):
                return self.async_create_entry(title="", data=user_input)
            errors["base"] = "bad_band"
        current = user_input or self.config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_CLIMATE_MIN,
                    description={"suggested_value": current.get(CONF_CLIMATE_MIN)},
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_CLIMATE_MAX,
                    description={"suggested_value": current.get(CONF_CLIMATE_MAX)},
                ): vol.Coerce(float),
                vol.Required(
                    CONF_DAILY_LIMIT,
                    default=current.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT),
                ): vol.All(vol.Coerce(int), vol.Range(min=0, max=500)),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
