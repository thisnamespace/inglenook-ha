"""The guests' part of Inglenook's settings."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    AreaSelector,
    AreaSelectorConfig,
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import guest_rules as rules
from .const import (
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    CONF_GUEST_ALLERGIES,
    CONF_GUEST_BEDTIMES,
    CONF_GUEST_CALENDARS,
    CONF_GUEST_CERTIFICATE,
    CONF_GUEST_CERTIFICATE_KEY,
    CONF_GUEST_CHILDREN,
    CONF_GUEST_CONTACTS,
    CONF_GUEST_FOOD,
    CONF_GUEST_HOST,
    CONF_GUEST_LET_IN,
    CONF_GUEST_MINUTES,
    CONF_GUEST_PORT,
    CONF_GUEST_ROOMS,
    CONF_GUEST_SHARED_ROOMS,
    CONF_GUEST_THERMOSTATS,
    CONF_GUEST_WIFI,
    CONF_GUEST_WIFI_PASSWORD,
    CONF_GUESTS,
    CONF_GUESTS_ON,
    CONF_SCREEN,
    CONF_SCREEN_CALENDARS,
    CONF_SCREEN_ON,
    DEFAULT_GUEST_PORT,
)
from .guest_page import emergency_number
from .place_rule import valid_band
from .spaces import childrens_rooms

LONGEST_ALLERGIES = 2000
LONGEST, MOST_ROWS = 1000, 20  # in one box, and how many of each


def _rows(called: str, /, **fields: Any) -> ObjectSelector:
    """A list the owner adds to, one thing at a time."""
    first = next(iter(fields))
    return ObjectSelector(
        ObjectSelectorConfig(
            fields={
                key: {"selector": {"text": {"multiline": True}} if kind == "words" else {kind: {}}, "required": kind != "words" and key != "note"}
                for key, kind in fields.items()
            },
            multiple=True, label_field=first, description_field=list(fields)[1], translation_key=called,
        )
    )


def guests_form(options: Mapping[str, Any]) -> section:
    kept = options.get(CONF_GUESTS, {})
    calendars = kept.get(CONF_GUEST_CALENDARS) or ([] if kept.get(CONF_GUESTS_ON) else options.get(CONF_SCREEN, {}).get(CONF_SCREEN_CALENDARS, []))
    words = lambda key: vol.Optional(key, description={"suggested_value": kept.get(key)})  # noqa: E731  a suggestion can be cleared
    rooms, things = AreaSelector(AreaSelectorConfig(multiple=True)), lambda domain: EntitySelector(EntitySelectorConfig(domain=domain, multiple=True))
    return section(
        vol.Schema(
            {
                vol.Required(CONF_GUESTS_ON, default=kept.get(CONF_GUESTS_ON, False)): BooleanSelector(),
                **{
                    vol.Optional(kind, default=[each for each in rules.MAY_HAVE[kind] if each in kept.get(kind, rules.STARTS_WITH[kind])]): SelectSelector(
                        SelectSelectorConfig(options=list(rules.MAY_HAVE[kind]), multiple=True, mode=SelectSelectorMode.LIST, translation_key="guest_parts")
                    )
                    for kind in rules.KINDS
                },
                vol.Optional(CONF_GUEST_CONTACTS, default=kept.get(CONF_GUEST_CONTACTS, [])): _rows("guest_contacts", name="text", number="text", note="text"),
                vol.Optional(CONF_GUEST_BEDTIMES, default=kept.get(CONF_GUEST_BEDTIMES, [])): _rows("guest_bedtimes", name="text", time="time", note="text"),
                vol.Optional(CONF_GUEST_CHILDREN, default=kept.get(CONF_GUEST_CHILDREN, [])): _rows("guest_children", name="text", routine="words", likes="words", dislikes="words"),
                vol.Optional(CONF_GUEST_FOOD, default=kept.get(CONF_GUEST_FOOD, [])): _rows("guest_food", what="text", time="time", note="text"),
                words(CONF_GUEST_ALLERGIES): TextSelector(TextSelectorConfig(multiline=True)),
                vol.Optional(CONF_GUEST_CALENDARS, default=calendars): things("calendar"),
                vol.Optional(CONF_GUEST_ROOMS, default=kept.get(CONF_GUEST_ROOMS, [])): rooms,
                vol.Optional(CONF_GUEST_SHARED_ROOMS, default=kept.get(CONF_GUEST_SHARED_ROOMS, [])): rooms,
                vol.Optional(CONF_GUEST_THERMOSTATS, default=kept.get(CONF_GUEST_THERMOSTATS, [])): things("climate"),
                vol.Required(CONF_GUEST_MINUTES, default=kept.get(CONF_GUEST_MINUTES, rules.MINUTES)): NumberSelector(
                    NumberSelectorConfig(min=rules.FEWEST_MINUTES, max=rules.MOST_MINUTES, step=5, mode=NumberSelectorMode.BOX)
                ),
                words(CONF_GUEST_WIFI): TextSelector(),
                words(CONF_GUEST_WIFI_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Optional(CONF_GUEST_LET_IN, default=kept.get(CONF_GUEST_LET_IN, [])): things("person"),
                vol.Required(CONF_GUEST_PORT, default=kept.get(CONF_GUEST_PORT, DEFAULT_GUEST_PORT)): vol.All(vol.Coerce(int), vol.Range(min=1024, max=65535)),
                words(CONF_GUEST_HOST): TextSelector(),
                words(CONF_GUEST_CERTIFICATE): TextSelector(),
                words(CONF_GUEST_CERTIFICATE_KEY): TextSelector(),
            }
        ),
        {"collapsed": True},
    )


def worries(options: Mapping[str, Any]) -> list[str]:
    """Things that could be meant, and are worth saying once each."""
    settings = options.get(CONF_GUESTS, {})
    unseen = rules.unseen(settings) if settings.get(CONF_GUESTS_ON) else []
    return [f"guests_{each}_not_shown" for each in dict.fromkeys("allergies" if each == rules.ALLERGIES else "children" for each in unseen)]


def problem(hass: HomeAssistant, options: Mapping[str, Any]) -> str | None:
    """What's wrong with what was typed, if anything is. Nothing is checked while it's off."""
    settings = options.get(CONF_GUESTS, {})
    if not settings.get(CONF_GUESTS_ON):
        return None
    host, warm = settings.get(CONF_GUEST_HOST) or "", any(rules.HEATING in settings.get(kind, ()) for kind in rules.KINDS)
    if not options.get(CONF_SCREEN, {}).get(CONF_SCREEN_ON):
        return "guests_need_screen"
    if any(rules.CALL in settings.get(kind, ()) for kind in rules.KINDS) and not emergency_number(hass, options):
        return "guests_need_number"
    if warm and valid_band(options.get(CONF_CLIMATE_MIN), options.get(CONF_CLIMATE_MAX)) is None:
        return "guests_need_limits"
    if childrens_rooms(options) & set(settings.get(CONF_GUEST_SHARED_ROOMS, [])):
        return "guests_childs_room"
    if hass.http and settings.get(CONF_GUEST_PORT) == hass.http.server_port:
        return "guests_port"
    if any(each in host for each in "/:@#? "):
        return "guests_address"
    if bool(settings.get(CONF_GUEST_CERTIFICATE)) != bool(settings.get(CONF_GUEST_CERTIFICATE_KEY)) or settings.get(CONF_GUEST_CERTIFICATE) and not host:
        return "guests_certificate"
    if len(settings.get(CONF_GUEST_ALLERGIES) or "") > LONGEST_ALLERGIES:
        return "guests_allergies"
    typed = [settings.get(each) or [] for each in (CONF_GUEST_BEDTIMES, CONF_GUEST_CHILDREN, CONF_GUEST_CONTACTS, CONF_GUEST_FOOD)]
    if any(len(rows) > MOST_ROWS or any(len(str(value)) > LONGEST for row in rows for value in row.values()) for rows in typed):
        return "guests_too_long"
    return None
