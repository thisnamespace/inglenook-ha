"""Config and options flow for Inglenook.

The API key is entered at setup and can be changed later. What a room may use, the heating band and the
daily limit on general questions are set later in options. Nothing here is committed to
the repo: Home Assistant stores the entry on the machine.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.httpx_client import get_async_client
from homeassistant.helpers.selector import (
    ActionSelector,
    AreaSelector,
    AreaSelectorConfig,
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)

from .const import (
    CHILD,
    CONF_CHILD_DARK_FROM,
    CONF_CHILD_DARK_UNTIL,
    CONF_CHILD_LAMPS,
    CONF_CHILD_NAME,
    CONF_CHILD_ROOM,
    CONF_ALOUD,
    CONF_ALWAYS,
    CONF_API_KEY,
    CONF_ASKING,
    CONF_BLOCKED_SITES,
    CONF_CALENDARS,
    CONF_CAMERA_DASHBOARDS,
    CONF_CAMERA_MINUTES,
    CONF_CAMERA_PLAYERS,
    CONF_CAMERAS,
    CONF_CHILD_APPS,
    CONF_CHILD_MUSIC,
    CONF_CHILD_RADIO,
    CONF_CHILDREN,
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    CONF_CONTROLS,
    CONF_DAILY_LIMIT,
    CONF_FAMILY,
    CONF_GUESTS,
    CONF_GUESTS_ON,
    CONF_LEVEL,
    CONF_LISTS,
    CONF_MODEL,
    CONF_NAME,
    CONF_NEVER,
    CONF_OLDER,
    CONF_OLDER_NAMES,
    CONF_PRIVATE_WORDS,
    CONF_QUIET_FROM,
    CONF_QUIET_ROOMS,
    CONF_QUIET_TO,
    CONF_SAFETY,
    CONF_SCENES,
    CONF_PHONES,
    CONF_PHONES_ON,
    CONF_PHONES_SPOKEN,
    CONF_PHONES_TAKE_DOWN,
    CONF_SERVICES,
    CONF_SCREEN,
    CONF_SCREEN_CALENDARS,
    CONF_SCREEN_CHORES,
    CONF_SCREEN_DAYS,
    CONF_SCREEN_HOOKS,
    CONF_SCREEN_LOOK,
    CONF_SCREEN_MEALS,
    CONF_SCREEN_ON,
    CONF_SCREEN_PICTURE,
    CONF_SCREEN_PINS,
    CONF_SCREEN_PLAYING,
    CONF_SCREEN_REST,
    CONF_SCREEN_SEND,
    CONF_SCREEN_SEND_TV,
    CONF_SCREEN_SHOPPING,
    CONF_SCREEN_WEATHER,
    CONF_SHARED,
    CONF_VOICE_SENSORS,
    CONF_WELCOME,
    CONF_YOUNGER,
    CONF_YOUNGER_NAMES,
    DEFAULT_CAMERA_MINUTES,
    DEFAULT_DAILY_LIMIT,
    DEFAULT_MODEL,
    DEFAULT_QUIET_FROM,
    DEFAULT_QUIET_TO,
    DEFAULT_SCREEN_REST,
    DOMAIN,
    LOOKS,
    MODELS,
    PHONE,
)
from . import safety, settings_menu as menu
from .alerts import phones
from .brain import key_problem
from .controls import ALARMS, ANNOUNCE, CONTROLS, DAY, DEFAULT_CONTROLS, FOLLOW_UPS, LISTEN, QUESTIONS, WATCH, WEB_SEARCH
from .finding import every_app
from .guest_form import guests_form, problem as guests_problem, worries as guests_worries
from .levels import BALANCED, LEVELS
from .link_flow import PhoneFlow, phones_form
from .services_form import services_form, services_problem
from .names import guessed
from .permission import DONT_ASK, EACH_TIME, LEARN, MODES, TOPICS
from .persona import DEFAULT_NAME, valid_name
from .phone_pins import async_take_down
from .place_rule import valid_band
from .season import KINDS
from .scenes import unsafe_scenes
from .sending import async_valid
from .spaces import childrens_rooms
from .watch import allowed_from_a_room

BOXES = [*CONTROLS, ALARMS, ANNOUNCE, WATCH, DAY, QUESTIONS, WEB_SEARCH, FOLLOW_UPS, LISTEN]

_SITE = re.compile(r"(?:[a-z0-9-]+\.)+[a-z]{2,}")


def _site(typed: str) -> str:
    """"https://www.example.com/page" as "example.com"."""
    typed = typed.strip().casefold()
    host = urlsplit(typed if "//" in typed else f"//{typed}").hostname or ""
    return host.removeprefix("www.")


_KEY_BOX = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
# Blank at set-up means no general questions, and nothing is ever sent
_KEY = {vol.Optional(CONF_API_KEY): _KEY_BOX}
_KEY_FORM = vol.Schema(_KEY)


def _tidy_name(hass: HomeAssistant, typed: str) -> str | None:
    """The name this home has picked, or None if it can't be used."""
    name = " ".join(typed.split())
    people = [state.name for state in hass.states.async_all("person")]
    return name if valid_name(name, people) else None


async def _key_error(hass: HomeAssistant, key: str) -> dict[str, str]:
    """A key is tried as it's typed in, so a wrong one isn't found out by asking a question."""
    if not key:
        return {}

    def client() -> Any:
        import anthropic

        return anthropic.AsyncAnthropic(api_key=key, http_client=http)

    http = get_async_client(hass)
    problem = await key_problem(await hass.async_add_executor_job(client))
    return {CONF_API_KEY: problem} if problem else {}


def _typed(user_input: dict[str, Any]) -> dict[str, str]:
    """The key, without stray spaces from pasting it."""
    return {CONF_API_KEY: user_input.get(CONF_API_KEY, "").strip()}


def _children_form(hass: HomeAssistant, options: Mapping[str, Any]) -> section:
    """The children's rooms. Everywhere else, it speaks so as to suit anyone. Their names are picked
    from everyone at home, so nobody types one twice, and another can be added."""
    kept = options.get(CONF_CHILDREN, {})
    return section(
        vol.Schema(
            {
                **{
                    vol.Optional(key, default=kept.get(key, [])): AreaSelector(
                        AreaSelectorConfig(multiple=True)
                    )
                    for key in (CONF_YOUNGER, CONF_OLDER)
                },
                vol.Optional(
                    CONF_VOICE_SENSORS, default=kept.get(CONF_VOICE_SENSORS, [])
                ): EntitySelector(EntitySelectorConfig(domain="sensor", multiple=True)),
                **{
                    vol.Optional(key, default=kept.get(key, [])): SelectSelector(
                        SelectSelectorConfig(
                            options=list(dict.fromkeys([*kept.get(key, []), *options.get(CONF_FAMILY, [])])), multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN
                        )
                    )
                    for key in (CONF_YOUNGER_NAMES, CONF_OLDER_NAMES)
                },
                vol.Optional(
                    CONF_CHILD_APPS, default=kept.get(CONF_CHILD_APPS, [])
                ): SelectSelector(
                    SelectSelectorConfig(
                        # What the TVs list now, and what was picked before. Another can
                        # be typed, since some list nothing while they're off
                        options=[
                            app
                            for app in dict.fromkeys([*kept.get(CONF_CHILD_APPS, []), *every_app(hass)])
                            if allowed_from_a_room(app)
                        ],
                        multiple=True,
                        custom_value=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_CHILD_MUSIC, default=kept.get(CONF_CHILD_MUSIC, False)
                ): BooleanSelector(),
                vol.Required(
                    CONF_CHILD_RADIO, default=kept.get(CONF_CHILD_RADIO, False)
                ): BooleanSelector(),
            }
        ),
        {"collapsed": True},
    )


def _cameras_form(kept: dict[str, Any]) -> section:
    """Which cameras may go on a screen, and which screens."""
    return section(
        vol.Schema(
            {
                vol.Optional(CONF_CAMERAS, default=kept.get(CONF_CAMERAS, [])): EntitySelector(
                    EntitySelectorConfig(domain="camera", multiple=True)
                ),
                vol.Optional(
                    CONF_CAMERA_PLAYERS, default=kept.get(CONF_CAMERA_PLAYERS, [])
                ): EntitySelector(EntitySelectorConfig(domain="media_player", multiple=True)),
                vol.Optional(
                    CONF_CAMERA_DASHBOARDS, default=kept.get(CONF_CAMERA_DASHBOARDS, [])
                ): AreaSelector(AreaSelectorConfig(multiple=True)),
                vol.Required(
                    CONF_CAMERA_MINUTES, default=kept.get(CONF_CAMERA_MINUTES, DEFAULT_CAMERA_MINUTES)
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=120)),
            }
        ),
        {"collapsed": True},
    )


def _screen_form(kept: dict[str, Any]) -> section:
    """The family's screen, and what goes on it."""
    return section(
        vol.Schema(
            {
                vol.Required(CONF_SCREEN_ON, default=kept.get(CONF_SCREEN_ON, False)): BooleanSelector(),
                vol.Required(CONF_SCREEN_LOOK, default=kept.get(CONF_SCREEN_LOOK, LOOKS[0])): SelectSelector(
                    SelectSelectorConfig(options=list(LOOKS), mode=SelectSelectorMode.LIST, translation_key="look")
                ),
                vol.Optional(CONF_SCREEN_DAYS, default=kept.get(CONF_SCREEN_DAYS, list(KINDS))): SelectSelector(
                    SelectSelectorConfig(options=list(KINDS), multiple=True, mode=SelectSelectorMode.LIST, translation_key="special_days")
                ),
                **{
                    vol.Optional(key, default=kept.get(key, [])): EntitySelector(
                        EntitySelectorConfig(domain=domain, multiple=True)
                    )
                    for key, domain in (
                        (CONF_SCREEN_CALENDARS, "calendar"),
                        (CONF_SCREEN_MEALS, "calendar"),
                        (CONF_SCREEN_CHORES, "todo"),
                        (CONF_SCREEN_SHOPPING, "todo"),
                    )
                },
                vol.Optional(
                    CONF_SCREEN_WEATHER, description={"suggested_value": kept.get(CONF_SCREEN_WEATHER)}
                ): EntitySelector(EntitySelectorConfig(domain="weather")),
                vol.Optional(CONF_SCREEN_HOOKS, default=kept.get(CONF_SCREEN_HOOKS, [])): EntitySelector(
                    EntitySelectorConfig(domain="person", multiple=True)
                ),
                vol.Required(
                    CONF_SCREEN_PINS, default=kept.get(CONF_SCREEN_PINS, False)
                ): BooleanSelector(),
                vol.Required(
                    CONF_SCREEN_PLAYING, default=kept.get(CONF_SCREEN_PLAYING, False)
                ): BooleanSelector(),
                vol.Required(
                    CONF_SCREEN_PICTURE, default=kept.get(CONF_SCREEN_PICTURE, False)
                ): BooleanSelector(),
                # Suggestions, not defaults, so they can be cleared
                vol.Optional(
                    CONF_SCREEN_SEND_TV, description={"suggested_value": kept.get(CONF_SCREEN_SEND_TV)}
                ): EntitySelector(EntitySelectorConfig(domain="media_player")),
                vol.Optional(
                    CONF_SCREEN_SEND, description={"suggested_value": kept.get(CONF_SCREEN_SEND)}
                ): ActionSelector(),
                vol.Required(
                    CONF_SCREEN_REST, default=kept.get(CONF_SCREEN_REST, DEFAULT_SCREEN_REST)
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
            }
        ),
        {"collapsed": True},
    )


def _aloud_form(options: dict[str, Any]) -> section:
    """When it may speak without being spoken to, and where not."""
    kept = options.get(CONF_ALOUD, {})
    return section(
        vol.Schema(
            {
                vol.Required(CONF_QUIET_FROM, default=kept.get(CONF_QUIET_FROM, DEFAULT_QUIET_FROM)): TimeSelector(),
                vol.Required(CONF_QUIET_TO, default=kept.get(CONF_QUIET_TO, DEFAULT_QUIET_TO)): TimeSelector(),
                vol.Optional(
                    CONF_QUIET_ROOMS, default=kept.get(CONF_QUIET_ROOMS, sorted(childrens_rooms(options)))
                ): AreaSelector(AreaSelectorConfig(multiple=True)),
                vol.Optional(CONF_WELCOME, default=kept.get(CONF_WELCOME, [])): EntitySelector(
                    EntitySelectorConfig(
                        domain="binary_sensor", device_class=["door", "motion", "occupancy", "presence", "opening"], multiple=True
                    )
                ),
            }
        ),
        {"collapsed": True},
    )


def _level_box() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=list(LEVELS), mode=SelectSelectorMode.DROPDOWN, translation_key=CONF_LEVEL
        )
    )


def _at_level(level: str) -> dict[str, Any]:
    boxes, asking = LEVELS[level]
    return {CONF_CONTROLS: [box for box in BOXES if box in boxes], CONF_ASKING: asking}


def _safety_form(hass: HomeAssistant, kept: dict[str, Any]) -> section:
    """Who to call and who to alert. Filled in for the UK, and blank elsewhere."""
    now = {**safety.defaults(hass.config.country), **kept}
    found = phones(hass)
    # One that's been chosen stays listed, even if that phone is off the system
    options = {**{phone: phone for phone in now[safety.PHONES]}, **found}
    return section(
        vol.Schema(
            {
                vol.Optional(safety.PHONES, default=now[safety.PHONES]): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=k, label=v) for k, v in options.items()],
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                **{
                    vol.Required(key, default=now[key]): BooleanSelector()
                    for key in (safety.ALERT_EMERGENCY, safety.ALERT_CRISIS)
                },
                **{
                    vol.Optional(key, default=now[key]): SelectSelector(
                        SelectSelectorConfig(
                            options=list(safety.FOUND), multiple=True, mode=SelectSelectorMode.DROPDOWN, translation_key="found"
                        )
                    )
                    for key in (safety.WAKE_FOR, safety.TELL_FOR)
                },
                vol.Required(safety.SAY_ALOUD, default=now[safety.SAY_ALOUD]): BooleanSelector(),
                vol.Optional(safety.LEAVE_OUT, default=now[safety.LEAVE_OUT]): EntitySelector(
                    EntitySelectorConfig(domain=["binary_sensor", "alarm_control_panel"], multiple=True)
                ),
                **{
                    # A suggestion, not a default, so it can be cleared
                    vol.Optional(key, description={"suggested_value": now[key]}): TextSelector()
                    for key in (
                        safety.NUMBER, safety.GAS_LINE, safety.LISTENER, safety.CHILD_LISTENER, safety.HARM_HELPLINE
                    )
                },
            }
        ),
        {"collapsed": True},
    )


class InglenookConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up Inglenook with the family's own API key."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors = {}
        typed = (user_input or {}).get(CONF_NAME, DEFAULT_NAME)
        if user_input is not None:
            errors = await _key_error(self.hass, _typed(user_input)[CONF_API_KEY])
            if (name := _tidy_name(self.hass, typed)) is None:
                errors[CONF_NAME] = "bad_name"
            if not errors:
                self._data = _typed(user_input)
                self._options = {
                    CONF_NAME: name,
                    CONF_FAMILY: user_input.get(CONF_FAMILY, []),
                    **_at_level(user_input.get(CONF_LEVEL, BALANCED)),
                }
                return await self.async_step_phones()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=typed): TextSelector(),
                    vol.Optional(
                        CONF_FAMILY, default=(user_input or {}).get(CONF_FAMILY, guessed(self.hass))
                    ): TextSelector(TextSelectorConfig(multiple=True)),
                    vol.Required(CONF_LEVEL, default=BALANCED): _level_box(),
                    **_KEY,
                }
            ),
            errors=errors,
        )

    async def async_step_phones(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Who hears about smoke. Asked now, since a home that never finds the setting
        would think it was covered. With no phone to pick, the repairs list says so."""
        found = phones(self.hass)
        if user_input is None and found:
            boxes = SelectSelector(
                SelectSelectorConfig(
                    options=[SelectOptionDict(value=k, label=v) for k, v in found.items()],
                    multiple=True, mode=SelectSelectorMode.LIST,
                )
            )
            return self.async_show_form(
                step_id="phones", data_schema=vol.Schema({vol.Optional(safety.PHONES, default=[]): boxes})
            )
        chosen = (user_input or {}).get(safety.PHONES, [])
        options = {**self._options, **({CONF_SAFETY: {safety.PHONES: chosen}} if chosen else {})}
        return self.async_create_entry(title="Inglenook", data=self._data, options=options)

    async def async_on_create_entry(self, result: config_entries.ConfigFlowResult) -> config_entries.ConfigFlowResult:
        """Straight on to the rest of the settings, so nobody has to go looking for them."""
        more = await self.hass.config_entries.options.async_init(result["result"].entry_id)
        return {**result, "next_flow": (config_entries.FlowType.OPTIONS_FLOW, more["flow_id"])}

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Change the key, or take it out, and keep everything else."""
        return await self._change_the_key("reconfigure", self._get_reconfigure_entry(), user_input)

    async def async_step_reauth(self, _entry_data: Mapping[str, Any]) -> config_entries.ConfigFlowResult:
        """The provider has turned the key away."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        return await self._change_the_key("reauth_confirm", self._get_reauth_entry(), user_input)

    async def _change_the_key(
        self, step: str, entry: config_entries.ConfigEntry, user_input: dict[str, Any] | None
    ) -> config_entries.ConfigFlowResult:
        errors = {}
        if user_input is not None:
            errors = await _key_error(self.hass, _typed(user_input)[CONF_API_KEY])
            if not errors:
                # Changing it is enough: Inglenook starts again when its settings change
                self.hass.config_entries.async_update_entry(entry, data=_typed(user_input))
                return self.async_abort(reason="reconfigure_successful")
        return self.async_show_form(step_id=step, data_schema=_KEY_FORM, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(
        entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return InglenookOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: config_entries.ConfigEntry
    ) -> dict[str, type[config_entries.ConfigSubentryFlow]]:
        return {CHILD: ChildFrameFlow, PHONE: PhoneFlow}


class ChildFrameFlow(config_entries.ConfigSubentryFlow):
    """A child, their room and the lamps in it. A grown-up picks chores and presents on the
    Stars and stickers page, where they're quick to change."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        return await self._ask("user", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        return await self._ask("reconfigure", user_input, dict(self._get_reconfigure_subentry().data))

    async def _ask(self, step: str, typed: dict[str, Any] | None, kept: dict[str, Any]) -> config_entries.SubentryFlowResult:
        errors: dict[str, str] = {}
        if typed is not None:
            typed = {**typed, CONF_CHILD_NAME: " ".join(typed[CONF_CHILD_NAME].split())}
            if not typed[CONF_CHILD_NAME]:
                errors[CONF_CHILD_NAME] = "no_name"
            if not errors and step == "user":
                return self.async_create_entry(title=typed[CONF_CHILD_NAME], data=typed)
            if not errors:
                return self.async_update_and_abort(
                    self._get_entry(), self._get_reconfigure_subentry(), title=typed[CONF_CHILD_NAME], data=typed
                )
            kept = typed
        return self.async_show_form(
            step_id=step,
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CHILD_NAME, default=kept.get(CONF_CHILD_NAME, "")): TextSelector(),
                    vol.Optional(CONF_CHILD_ROOM, description={"suggested_value": kept.get(CONF_CHILD_ROOM)}): AreaSelector(),
                    vol.Optional(CONF_CHILD_LAMPS, default=kept.get(CONF_CHILD_LAMPS, [])): EntitySelector(
                        EntitySelectorConfig(domain="light", multiple=True)
                    ),
                    vol.Optional(CONF_CHILD_DARK_FROM, description={"suggested_value": kept.get(CONF_CHILD_DARK_FROM, "19:00:00" if step == "user" else None)}): TimeSelector(),
                    vol.Optional(CONF_CHILD_DARK_UNTIL, description={"suggested_value": kept.get(CONF_CHILD_DARK_UNTIL, "07:00:00" if step == "user" else None)}): TimeSelector(),
                }
            ),
        )


class InglenookOptionsFlow(config_entries.OptionsFlow):
    """A short menu, and a page for each row of it (settings_menu.py). A page is saved as it's
    submitted, and the menu comes back, so nothing's lost by closing it and nothing has to be
    done in one go."""

    def __init__(self) -> None:
        self._worried: set[str] | None = None
        self._said = ""
        self._opened: set[str] = set()  # pages just switched on, with the rest of their boxes to fill in
        self._held: dict[str, Any] = {}  # what's been typed while a privacy level is looked over

    async def async_step_init(self, _input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        said, self._said = self._said, ""
        return self.async_show_menu(step_id="init", menu_options=list(menu.PAGES), description_placeholders={"said": said, **_now(self.hass, self.config_entry)})

    async def async_step_people(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self._page(menu.PEOPLE, user_input)

    async def async_step_rooms(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self._page(menu.ROOMS, user_input)

    async def async_step_connections(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self._page(menu.CONNECTIONS, user_input)

    async def async_step_screens(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self._page(menu.SCREENS, user_input)

    async def async_step_phones(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self._page(menu.PHONES, user_input)

    async def async_step_guests(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self._page(menu.GUESTS, user_input)

    async def async_step_ai(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        level = user_input.pop(CONF_LEVEL, None) if user_input else None
        if level:  # shown before it's kept, since it ticks boxes that are on another page
            errors, _ = await self._wrong(menu.AI, self.config_entry.options, menu.merged(menu.AI, self.config_entry.options, user_input))
            if not errors:
                self._held = {**user_input, **_at_level(level)}
                return await self.async_step_level()
        return await self._page(menu.AI, user_input)

    async def async_step_level(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """What a privacy level would tick, to look over and change."""
        if user_input is None:
            boxes = _top_boxes(self.hass, self._held)
            return self.async_show_form(step_id="level", data_schema=vol.Schema({marker: box for marker, box in boxes.items() if marker in (CONF_CONTROLS, CONF_ASKING)}))
        page = {key: value for key, value in self._held.items() if key != CONF_CONTROLS} | {CONF_ASKING: user_input[CONF_ASKING]}
        options = {**self.config_entry.options, CONF_CONTROLS: user_input[CONF_CONTROLS]}
        return await self._page(menu.AI, page, options)

    async def async_step_safety(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self._page(menu.SAFETY, user_input)

    async def _page(self, page: str, user_input: dict[str, Any] | None, options: Mapping[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        was = self.config_entry.options
        options = was if options is None else options
        on, errors, about = menu.is_on(page, was) or page in self._opened, {}, {}
        if user_input is not None:
            options = menu.merged(page, options, user_input, on=on)
            if menu.is_on(page, options) and not on:
                self._opened.add(page)  # now it's on, there's more to ask
                on = True
            else:
                errors, about = await self._wrong(page, was, options)
                if not errors:
                    self._keep(options)
                    self._opened.discard(page)
                    return await self.async_step_init()
        return self.async_show_form(step_id=page, data_schema=menu.form(page, await self._every_box(options), on), errors=errors, description_placeholders=about)

    def _keep(self, options: dict[str, Any]) -> None:
        down = options.get(CONF_PHONES, {}).pop(CONF_PHONES_TAKE_DOWN, [])
        if down:
            self.hass.async_create_task(async_take_down(self.hass, down), "Taking down pictures that phones pinned")
        self.hass.config_entries.async_update_entry(self.config_entry, options=options)
        self._said = "**Saved.** "

    async def _every_box(self, options: Mapping[str, Any]) -> dict[str | None, vol.Schema]:
        """All the boxes there are, by the part of the options they're kept in."""
        return {
            None: vol.Schema(_top_boxes(self.hass, options)),
            CONF_SCREEN: _screen_form(options.get(CONF_SCREEN, {})).schema,
            CONF_ALOUD: _aloud_form(options).schema,
            CONF_CAMERAS: _cameras_form(options.get(CONF_CAMERAS, {})).schema,
            CONF_CHILDREN: _children_form(self.hass, options).schema,
            CONF_SAFETY: _safety_form(self.hass, options.get(CONF_SAFETY, {})).schema,
            CONF_GUESTS: guests_form(options).schema,
            CONF_PHONES: phones_form(self.hass, options.get(CONF_PHONES, {})).schema,
            CONF_SERVICES: (await services_form(self.hass, options.get(CONF_SERVICES, {}))).schema,
        }

    async def _wrong(self, page: str, was: Mapping[str, Any], options: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
        """What's wrong with these, each with the boxes to look at. Something that was wrong before,
        and has nothing to do with this page, doesn't stop this one being saved."""
        if self._worried is None:  # what they left like that last time isn't brought up again
            self._worried = set(guests_worries(was))
        if page == menu.ROOMS:
            name = _tidy_name(self.hass, options.get(CONF_NAME, DEFAULT_NAME))
            if name is None:
                return {CONF_NAME: "bad_name"}, {}
            options[CONF_NAME] = name
            if refused := unsafe_scenes(self.hass, options.get(CONF_SCENES, [])):
                return {CONF_SCENES: "bad_scene"}, {"scenes": ", ".join(refused)}
        if page == menu.AI:
            if not all(_SITE.fullmatch(_site(each)) for each in options.get(CONF_BLOCKED_SITES, [])):
                return {"base": "bad_site"}, {}
            options[CONF_BLOCKED_SITES] = [_site(each) for each in options.get(CONF_BLOCKED_SITES, [])]
        if page == menu.SAFETY:  # cleared means none, not the default
            lines = (safety.NUMBER, safety.GAS_LINE, safety.LISTENER, safety.CHILD_LISTENER, safety.HARM_HELPLINE)
            kept = options.setdefault(CONF_SAFETY, {})
            kept.update({line: (kept.get(line) or "").strip() for line in lines})
        if page == menu.SCREENS and (send := options.get(CONF_SCREEN, {}).get(CONF_SCREEN_SEND)) and await async_valid(self.hass, send) is None:
            return {"base": "bad_action"}, {}
        if page == menu.CONNECTIONS and (said := await services_problem(self.hass, options, was)):
            return {"base": "services_script"}, said
        # The rest is about two pages at once, so whichever is changed last hears of it
        now, before = (self._between_pages(each) for each in (options, was))
        for wrong in now:
            if wrong not in before or page == _ABOUT[wrong]:
                return {"base": wrong}, {}
        if page == menu.GUESTS and (worry := next((each for each in guests_worries(options) if each not in self._worried), None)):
            self._worried.add(worry)  # said once, and then it's up to them
            return {"base": worry}, {}
        return {}, {}

    def _between_pages(self, options: Mapping[str, Any]) -> list[str]:
        low, high = options.get(CONF_CLIMATE_MIN), options.get(CONF_CLIMATE_MAX)
        found = [] if (low is None and high is None) or valid_band(low, high) else ["bad_band"]
        if childrens_rooms(options) & set(options.get(CONF_SHARED, [])):
            found.append("childs_room")
        if childrens_rooms(options) & set(options.get(CONF_PHONES, {}).get(CONF_PHONES_SPOKEN, [])):
            found.append("childs_room_kept")
        return [*found, *([wrong] if (wrong := guests_problem(self.hass, options)) else [])]


# The page that each of these is most about. All the rest are about the guests'
_ABOUT = defaultdict(lambda: menu.GUESTS, bad_band=menu.ROOMS, childs_room=menu.ROOMS, childs_room_kept=menu.PHONES)


def _many(number: int, one: str, more: str | None = None) -> str:
    return f"{number or 'No'} {one if number == 1 else more or one + 's'}"


def _now(hass: HomeAssistant, entry: config_entries.ConfigEntry) -> dict[str, str]:
    """A few words for each row of the menu, so it says how things are without opening it."""
    options = entry.options
    screen, phones, guests, safe, services = (options.get(each, {}) for each in (CONF_SCREEN, CONF_PHONES, CONF_GUESTS, CONF_SAFETY, CONF_SERVICES))
    children, linked = childrens_rooms(options), [each for each in entry.subentries.values() if each.subentry_type == PHONE]
    calendars = {*options.get(CONF_CALENDARS, []), *(each for key in (CONF_SCREEN_CALENDARS, CONF_SCREEN_MEALS) for each in screen.get(key, []))}
    lists = {*options.get(CONF_LISTS, []), *(each for key in (CONF_SCREEN_CHORES, CONF_SCREEN_SHOPPING) for each in screen.get(key, []))}
    asks, look = {EACH_TIME: "Asks every time", DONT_ASK: "Looks things up without asking"}, {"cork": "Corkboard", "framed": "Framed board"}
    limit, offered = options.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT), sum(1 for each in services.values() if each)
    return {
        "people": ", ".join([_many(len(options.get(CONF_FAMILY, [])), "person", "people"), *([_many(len(children), "child's room", "children's rooms")] if children else [])]),
        "rooms": f"Called {options.get(CONF_NAME, DEFAULT_NAME)}. {_many(len(options.get(CONF_CONTROLS, DEFAULT_CONTROLS)), 'thing')} a room may do",
        "connections": ", ".join([_many(len(calendars), "calendar"), _many(len(lists), "list").lower(), *([_many(offered, "kind of service", "kinds of service")] if offered else [])]),
        "screens": look.get(screen.get(CONF_SCREEN_LOOK, "cork"), "A picture for the season") if screen.get(CONF_SCREEN_ON) else "Off",
        "phones": (_many(len(linked), "phone") + " linked") if phones.get(CONF_PHONES_ON) else "Off",
        "guests": "Can be let in" if guests.get(CONF_GUESTS_ON) else "Off",
        "ai": "No AI" if not entry.data.get(CONF_API_KEY) or not limit else f"{asks.get(options.get(CONF_ASKING), 'Asks first')}, up to {limit} a day",
        "safety": _many(len(safe.get(safety.PHONES, [])), "phone") + " to alert",
    }


def _top_boxes(hass: HomeAssistant, current: Mapping[str, Any]) -> dict[Any, Any]:
    """The settings that aren't in a part of their own."""
    return {
        vol.Required(CONF_NAME, default=current.get(CONF_NAME, DEFAULT_NAME)): TextSelector(),
        vol.Optional(CONF_LEVEL): _level_box(),
        vol.Required(CONF_CONTROLS, default=[c for c in BOXES if c in current.get(CONF_CONTROLS, DEFAULT_CONTROLS)]): SelectSelector(
            SelectSelectorConfig(options=BOXES, multiple=True, mode=SelectSelectorMode.LIST, translation_key=CONF_CONTROLS)
        ),
        vol.Required(CONF_ASKING, default=current.get(CONF_ASKING, LEARN)): SelectSelector(
            SelectSelectorConfig(options=list(MODES), mode=SelectSelectorMode.DROPDOWN, translation_key=CONF_ASKING)
        ),
        **{
            vol.Optional(key, default=current.get(key, [])): SelectSelector(
                SelectSelectorConfig(options=list(TOPICS), multiple=True, mode=SelectSelectorMode.DROPDOWN, translation_key="topics")
            )
            for key in (CONF_ALWAYS, CONF_NEVER)
        },
        vol.Optional(CONF_CALENDARS, default=current.get(CONF_CALENDARS, [])): EntitySelector(EntitySelectorConfig(domain="calendar", multiple=True)),
        vol.Optional(CONF_LISTS, default=current.get(CONF_LISTS, [])): EntitySelector(EntitySelectorConfig(domain="todo", multiple=True)),
        vol.Optional(CONF_SCENES, default=current.get(CONF_SCENES, [])): EntitySelector(EntitySelectorConfig(domain="scene", multiple=True)),
        **{vol.Optional(key, description={"suggested_value": current.get(key)}): vol.Coerce(float) for key in (CONF_CLIMATE_MIN, CONF_CLIMATE_MAX)},
        vol.Required(CONF_MODEL, default=model if (model := current.get(CONF_MODEL)) in MODELS else DEFAULT_MODEL): SelectSelector(
            SelectSelectorConfig(options=list(MODELS), mode=SelectSelectorMode.DROPDOWN, translation_key=CONF_MODEL)
        ),
        vol.Required(CONF_DAILY_LIMIT, default=current.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT)): vol.All(vol.Coerce(int), vol.Range(min=0, max=500)),
        vol.Optional(CONF_FAMILY, default=current.get(CONF_FAMILY, guessed(hass))): TextSelector(TextSelectorConfig(multiple=True)),
        **{vol.Optional(key, default=current.get(key, [])): TextSelector(TextSelectorConfig(multiple=True)) for key in (CONF_PRIVATE_WORDS, CONF_BLOCKED_SITES)},
        vol.Optional(CONF_SHARED, default=current.get(CONF_SHARED, [])): AreaSelector(AreaSelectorConfig(multiple=True)),
    }
