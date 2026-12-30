"""The Inglenook conversation entity.

An emergency, or someone who isn't all right, comes before everything (safety.py).

Nothing else is done if the voice assistant hears or speaks through a cloud
service (voice.py).

Order of work for each request, once its name has been taken off the front:
  0. A greeting, or a question about the day ahead: answered by plain code, from
     what the owner picked. A model never sees any of it.
  1. Home Assistant's local matching, but only for what a room is allowed (the
     place rule, as an intent filter). Lights, timers and heating stop here with
     no AI, and work with the internet down.
  2. Recognised but not allowed: one fixed answer, and no model is called.
  3. A conversion is worked out here, with nothing sent.
  4. Not recognised: a second look, because a hidden lock isn't recognised in
     step 1. Anything about the home gets the same fixed answer.
  5. What is left is a general question. It asks before looking it up, unless it has
     been told that's fine for this kind of thing (permission.py). Then the words alone go to a model,
     with private ones swapped for aliases, up to a daily limit. If follow-up
     questions are ticked, the last few from the same speaker go too.

Every request this entity sees comes from a room-class satellite; the private,
per-person half lives in the app, not here.
"""
from __future__ import annotations

import asyncio
import random
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.conversation import (
    ConversationEntity,
    ConversationEntityFeature,
    ConversationInput,
    ConversationResult,
)
from homeassistant.components.conversation.agent_manager import get_agent_manager
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, intent
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.httpx_client import get_async_client
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .brain import Brain, DailyBudget, Reply, Search, answer, anthropic_brain, in_plain_words
from .const import (
    CONF_ALWAYS,
    CONF_API_KEY,
    CONF_ASKING,
    CONF_BLOCKED_SITES,
    CONF_CALENDARS,
    CONF_CHILD_APPS,
    CONF_CHILD_MUSIC,
    CONF_CHILDREN,
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    CONF_CONTROLS,
    CONF_DAILY_LIMIT,
    CONF_LISTS,
    CONF_MODEL,
    CONF_NAME,
    CONF_NEVER,
    CONF_OLDER,
    CONF_OLDER_NAMES,
    CONF_PRIVATE_WORDS,
    CONF_SCREEN,
    CONF_SCREEN_CALENDARS,
    CONF_SCREEN_CHORES,
    CONF_SCREEN_MEALS,
    CONF_SCREEN_SHOPPING,
    CONF_SAFETY,
    CONF_SCENES,
    CONF_VOICE_SENSORS,
    CONF_YOUNGER,
    CONF_YOUNGER_NAMES,
    DEFAULT_DAILY_LIMIT,
    DEFAULT_MODEL,
    LEARNED,
    MODELS,
    count_store_key,
)
from . import announce_words, board, cameras, covers, family, guard_check, link_shared, link_spoken, manner, message_words, music_words, pages, permission as ask_first, recipes, reminder_words, reminders, safety, spoken_rule, watch
from .alerts import PLAIN, async_alert, async_keep_telling
from .aloud import ALARM_SOUND, LIFE_AND_LIMB, async_say, is_there, quiet_times, speakers
from .aloud_words import NOT_ALOUD, fit_to_say, wakes_nobody
from .clock_words import say_how_long, time_of_day
from .controls import ALARMS, ANNOUNCE, DAY, DEFAULT_CONTROLS, FOLLOW_UPS, LISTEN, QUESTIONS, WATCH, WEB_SEARCH
from .convert import convert
from .day import anything_else, day_report
from .everyday_words import a_scene, each_thing, off_a_list, two_things
from .finding import App, Film, Finder, Player
from .follow_ups import KEEP_SECONDS, FollowUps, Turn
from .hearing import Hearing, has_a_sensor, heard_at
from .household import ask as read_from, async_events, async_lists, async_read
from .little_things import little_thing, say_again
from .more_by_voice import MoreByVoice
from .moving import async_may_move, async_meant
from .names import everyone
from .persona import DEFAULT_NAME, asks_for_the_day, courtesy, without_name
from .place_rule import Config, Place, ROOM_REFUSAL, valid_band
from .routing import (
    RoomGuard,
    asks_for_forbidden,
    decide_after_local,
    is_home_request,
    names_a_device,
    not_passed_on,
    says_only_it,
    sounds_like_a_command,
    without_lead_in,
)
from .scenes import unsafe_scenes
from .shield import Shield
from .showing import SCREENS
from .voice import async_speech_is_at_home
from .spaces import childrens_rooms, within_reach
from .timer_words import reworded
from .wiring import async_check
from .voice_words import DAY_OFF, HALF_DONE, KEEP_ASKING, LIST_NOT_READ, LIST_NOT_SAVED, NO_MEALS, NO_TV, NOT_AT_HOME, NOT_FROM_HERE, NOT_GUARDED, NOT_ON_THE_LIST, TOO_LONG, WHAT_TO_DO


# People and places are the shield's job. The rest aren't things in the home.
_NOT_THINGS = frozenset({"person", "zone", "weather", "sun", "conversation"})


_ADD_SHOPPING = ("HassShoppingListAddItem", "HassListAddItem")
_TICK_SHOPPING = ("HassShoppingListCompleteItem", "HassListCompleteItem")

# Each thing offered, by the name it was offered under
Offered = dict[str, tuple[Player, App | Film]]
OFFER_SECONDS = 60
MOST_ANNOUNCEMENTS, ANNOUNCE_WITHIN = 6, 600
REPLY_WITHIN = 5 * 60  # seconds that a room can answer the last message it was sent
SAME_ALERT, CAN_CALL_OFF = 2 * 60, 15 * 60
SAY_AGAIN_WITHIN = 2 * 60
A_DAY = 24 * 60 * 60
LONGEST_ASKED = 500  # letters. Nobody says more in one breath
MOST_LISTENS = 3  # in a row, with nobody having said its name
ANNOUNCE_WAIT = 2


# Who is speaking, worked out once for each request. A child, or None for anyone else.
_LISTENER: ContextVar[str | None] = ContextVar("listener", default=None)
# There's a voice sensor on that speaker, and it couldn't say who this is
_UNSURE: ContextVar[bool] = ContextVar("unsure", default=True)


def _origin(user_input: ConversationInput) -> str:
    return user_input.satellite_id or user_input.device_id or ""


def _as_heard(text: str) -> str:
    return " ".join(text.casefold().split()).strip(" .!?")


def _waiting_place(user_input: ConversationInput) -> str:
    """Where a yes has to come from: the same speaker, or the same typed chat."""
    return _origin(user_input) or user_input.conversation_id or ""


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Inglenook conversation entity from a config entry."""
    store: Store[dict] = Store(hass, 1, count_store_key(entry.entry_id))
    kept = await store.async_load() or {}
    ticked = bool(entry.data.get(CONF_API_KEY)) and QUESTIONS in entry.options.get(CONF_CONTROLS, DEFAULT_CONTROLS)
    limit = int(entry.options.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT))
    budget = DailyBudget(
        limit=limit if ticked else 0,
        day=date.fromisoformat(kept["day"]) if kept.get("day") else None,
        used=kept.get("used", 0),
    )
    brain = await _async_brain(hass, entry)
    async_add_entities([InglenookConversationEntity(entry, brain, budget, store)])


async def _async_brain(hass: HomeAssistant, entry: ConfigEntry) -> Brain:
    """Build the client off the event loop, since it reads certificates."""
    model = entry.options.get(CONF_MODEL, DEFAULT_MODEL)
    search = None
    if WEB_SEARCH in entry.options.get(CONF_CONTROLS, DEFAULT_CONTROLS):
        search = Search(
            country=hass.config.country,
            blocked=tuple(entry.options.get(CONF_BLOCKED_SITES, ())),
        )

    def create() -> Brain:
        import anthropic

        return anthropic_brain(
            anthropic.AsyncAnthropic(
                api_key=entry.data.get(CONF_API_KEY) or "none", http_client=http_client
            ),
            search,
            model if model in MODELS else DEFAULT_MODEL,
            entry.options.get(CONF_NAME) or DEFAULT_NAME,
            today=lambda: dt_util.now().date(),
        )

    http_client = get_async_client(hass)
    return await hass.async_add_executor_job(create)


class InglenookConversationEntity(MoreByVoice, ConversationEntity):
    """A conversation agent that enforces the place rule in code."""

    _attr_supported_features = ConversationEntityFeature.CONTROL

    def __init__(
        self, entry: ConfigEntry, brain: Brain, budget: DailyBudget, store: Store[dict]
    ) -> None:
        self._entry = entry
        self._brain = brain
        self._budget = budget
        self._store = store
        self._attr_unique_id = entry.entry_id
        self._attr_name = entry.options.get(CONF_NAME) or DEFAULT_NAME
        # The same whatever the home calls it, so voice assistants keep working
        self.entity_id = "conversation.inglenook"
        self._asked_the_day: dict[str, float] = {}
        self._pending: dict[str, tuple[ask_first.Pending, CALLBACK_TYPE]] = {}
        self._yeses: dict[str, int] = {}
        self._offered: set[str] = set()
        self._times_asked = 0
        self._hearing = Hearing()
        self._finder: Finder | None = None
        # What was last offered in each place, and until when
        self._offered_to_watch: dict[str, tuple[float, Offered]] = {}
        self._was_a_child: dict[str, bool] = {}
        # "Play it in an hour", from a child, is still from a child in an hour
        self._childs_commands: dict[tuple[str | None, str], float] = {}
        # The last alert sent, by kind and room, and the last thing said at each speaker
        self._alerted: dict[tuple[str, str | None], float] = {}
        self._last_said: dict[str, tuple[float, ConversationResult]] = {}
        self._listened_on: dict[str, int] = {}
        # An alarm or reminder that still needs a time, and until when it's waited for
        self._announced: list[float] = []
        # The room that last sent each room a message, and until when it can be answered.
        # Never the words
        self._messages: dict[str, tuple[float, str]] = {}
        self._answered: dict[str | None, list[float]] = {}
        self._needs_a_time: dict[str, tuple[float, reminder_words.Asked]] = {}
        # "Which one?" and "What should I say?", waiting for the answer
        self._which_one: dict[str, tuple[float, list[reminders.Kept]]] = {}
        self._to_say: dict[str, tuple[float, announce_words.Announcement]] = {}
        self._just_set: dict[str, tuple[float, reminders.Kept]] = {}
        self._talks = FollowUps()
        self._forget_later: dict[str, CALLBACK_TYPE] = {}
        self._gone = False
        self._holds: bool | None = None  # whether the guard has been shown to work

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        @callback
        def look() -> None:
            guard_check.async_report(self.hass, self.entity_id, self._holds, tried=self._holds is not None)
            self.hass.async_create_background_task(async_check(self.hass, self.entity_id), "inglenook wiring check")

        async def test() -> None:
            self._holds = None
            await self._guard_holds()

        @callback
        def test_again() -> None:
            self.hass.async_create_background_task(test(), "inglenook guard check")

        async def started(_hass: HomeAssistant) -> None:
            await self._guard_holds()
            await async_check(self.hass, self.entity_id)
            if self._gone:
                return
            self.async_on_remove(guard_check.async_watch(self.hass, look, test_again))

        self.async_on_remove(async_at_started(self.hass, started))

    async def _guard_holds(self) -> bool:
        """Tried when this starts, before anything is answered, and again when what a room
        can see has changed. One that couldn't be tried is tried again next time."""
        if self._holds is None:
            guard = self._guard(self._config())
            self._holds = await guard_check.async_holds(
                self.hass, guard, self.hass.config.language, self.entity_id
            )
            guard_check.async_report(self.hass, self.entity_id, self._holds)
        return bool(self._holds) and not (
            guard_check.acting_first(self.hass, self.entity_id) or guard_check.opening_by_voice(self.hass)
        )

    def _guard(self, config: Config) -> RoomGuard:
        return RoomGuard(
            place=Place.ROOM,
            config=config,
            resolve_targets=self._resolve_targets,
            is_place=self._is_place,
            covers_meant=lambda result: async_meant(self.hass, result),
            may_move=lambda entity_id: async_may_move(self.hass, entity_id),
        )

    async def async_will_remove_from_hass(self) -> None:
        self._gone = True
        for speaker in list(self._forget_later):
            self._forget(speaker)
        for waiting in list(self._pending):
            self._take_pending(waiting)

    @property
    def supported_languages(self) -> list[str]:
        """The rules, the safety phrases and the household's answers are all in English. In
        another language they would miss what was said, and nobody would know."""
        return ["en"]

    def _config(self, *, child: bool = False) -> Config:
        """Build the place-rule Config from the options.

        Heating stays off voice until a sensible band is set. The band is in
        Celsius, so it stays off too if Home Assistant works in Fahrenheit.
        Scenes are checked again here, since one can be edited after it's picked.
        """
        opts = self._entry.options
        controls = frozenset(opts.get(CONF_CONTROLS, DEFAULT_CONTROLS))
        if child:
            # Home Assistant plays the first match of any kind, which could be a film.
            # If a grown-up allows music by name, _music_for_a_child looks for music only
            controls -= {"play_by_name"}
        band = None
        if self.hass.config.units.temperature_unit == UnitOfTemperature.CELSIUS:
            band = valid_band(opts.get(CONF_CLIMATE_MIN), opts.get(CONF_CLIMATE_MAX))
        return Config(
            climate_band=band,
            controls=controls,
            scenes=frozenset(opts.get(CONF_SCENES, ()))
            - set(unsafe_scenes(self.hass, opts.get(CONF_SCENES, ()))),
        )

    def _resolve_targets(self, name: str) -> set[str]:
        """Every exposed device that answers to this name.

        This uses Home Assistant's own matcher, aliases included, so the guard
        judges the same devices the intent could act on. No match gives an empty
        set, which the guard denies."""
        match = intent.async_match_targets(
            self.hass,
            intent.MatchTargetsConstraints(
                name=name,
                assistant=conversation.DOMAIN,
                allow_duplicate_names=True,
            ),
        )
        return {state.entity_id for state in match.states} if match.is_match else set()

    def _is_place(self, name: str) -> bool:
        """Is this somewhere Home Assistant can say a person is?"""
        places = {"home", "away", "not_home", "out", "in", "here"}
        for state in self.hass.states.async_all("zone"):
            places.add(state.name.casefold())
        return name.strip().casefold() in places

    async def _async_handle_message(
        self,
        user_input: ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> ConversationResult:
        user_input = replace(user_input, text=without_name(user_input.text, self._attr_name))
        _LISTENER.set(self._who_is_speaking(user_input))
        origin, now = _origin(user_input), self.hass.loop.time()
        at, last = self._last_said.get(origin, (0.0, None))
        too_long = len(user_input.text) > LONGEST_ASKED
        user_input = replace(user_input, text=user_input.text[:LONGEST_ASKED])
        if last and say_again(user_input.text) and now - at < SAY_AGAIN_WITHIN:
            # A recipe's step may have been turned by touch since
            return self._turn_the_recipe(user_input) or last
        self._last_said.pop(origin, None)
        urgent = safety.spot(user_input.text) or self._urgent_in_a_message(user_input)
        if urgent or spoken_rule.is_worrying(user_input.text):
            link_spoken.hush(self.hass)  # nothing said in the next hour goes to anybody's phone
        if urgent:
            result = await self._handle_urgent(user_input, urgent)
        elif too_long:
            result = self._speak(user_input, TOO_LONG)
        else:
            result = await self._reply(user_input, chat_log)
        result = self._fit_to_be_heard(origin, result)
        # "What did it say?" may come from whoever is doing the hurting
        if origin and not (urgent and urgent.kind == safety.HARM):
            self._last_said[origin] = (self.hass.loop.time(), result)
        return result

    def _fit_to_be_heard(self, origin: str, result: ConversationResult) -> ConversationResult:
        """Whoever's words these were, they can't set off another assistant, and a room
        with the television on can't keep it listening for ever."""
        plain = result.response.speech.get("plain")
        if plain and plain.get("speech"):
            plain["speech"] = wakes_nobody(plain["speech"])
        turns = self._listened_on.get(origin, 0) + 1 if result.continue_conversation else 0
        if turns > MOST_LISTENS:
            result.continue_conversation, turns = False, 0
        self._listened_on[origin] = turns
        return result

    async def _reply(self, user_input: ConversationInput, chat_log: conversation.ChatLog) -> ConversationResult:
        if safety.false_alarm(user_input.text) and (called_off := self._call_it_off(user_input)):
            return called_off
        if ringing := await self._stop_ringing(user_input):
            return ringing
        if not await async_speech_is_at_home(self.hass, self.entity_id):
            return self._speak(user_input, NOT_AT_HOME)
        if not await self._guard_holds():
            return self._speak(user_input, NOT_GUARDED)
        if (pending := self._take_pending(_waiting_place(user_input))) and (
            said := ask_first.reply_to_ask(user_input.text)
        ):
            if self._listener(user_input) and said in (ask_first.YES, ask_first.ALWAYS):
                # A grown-up was asked, and a child answered
                return self._speak(user_input, manner.NEEDS_A_GROWN_UP)
            return await self._after_asking(user_input, pending, said)
        if self._ticked(WATCH) and (tv := await self._chose(user_input)):
            return tv
        if remembered := await self._remind(user_input):
            return remembered
        if forgotten := await self._forget_what_was_kept(user_input):
            return forgotten
        if announced := await self._announce(user_input):
            return announced
        if cooking := self._turn_the_recipe(user_input):
            return cooking
        if at_home := await self._answer_at_home(user_input):
            return at_home
        if camera := await self._show_a_camera(user_input):
            return camera
        if turned := self._turn_the_page(user_input):
            return turned
        if skipped := await self._next_episode(user_input):
            return skipped
        scene = a_scene(user_input.text, self._scene_names())
        if not scene and self._ticked(WATCH) and (tv := await self._answer_about_tv(user_input)):
            return tv

        guard = self._guard(self._config(child=bool(self._listener(user_input))))

        if done := await self._blinds_or_fan(user_input) or await self._play_music(user_input):
            return done
        if both := await self._two_at_once(user_input, chat_log, guard):
            return both
        if shopped := await self._on_the_familys_list(user_input, guard):
            return shopped
        try:
            response = await conversation.async_handle_intents(
                self.hass,
                self._as_home_assistant_needs_it(user_input),
                chat_log,
                intent_filter=guard,
            )
        except intent.UnknownIntent:
            # Allowed, but nothing here handles it: the weather, say, in a home
            # with no forecast. Nothing has been done, so carry on.
            response = None
        if response is not None:
            handled = response.intent
            if handled is not None and handled.intent_type == intent.INTENT_NEVERMIND:
                self._forget(self._speaker(user_input))
            if handled is not None and handled.intent_type == intent.INTENT_SET_POSITION and response.response_type is not intent.IntentResponseType.ERROR:
                response.async_set_speech(covers.now_at(handled.slots["position"]["value"]))
            if self._listener(user_input):
                self._remember_who_asked(user_input, handled)
                self._soften(response)
            return ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )

        decision = decide_after_local(False, guard)
        if decision == "refuse":
            if music := await self._music_for_a_child(user_input):
                return music
            if reminder_words.while_ringing(user_input.text):
                return self._speak(user_input, reminder_words.NOTHING_RINGING)
            none_here = guard.nothing_there and not asks_for_forbidden(user_input.text) and two_things(user_input.text) is None
            return self._speak(user_input, covers.NO_BLINDS if none_here else ROOM_REFUSAL)

        if sum_done := convert(user_input.text, uk=self.hass.config.country != "US"):
            await self._keep_for_phones(user_input, sum_done, spoken_rule.SUM)
            return self._speak(user_input, sum_done)

        if asks_for_forbidden(user_input.text):
            return self._speak(user_input, ROOM_REFUSAL)
        if self._ticked("blinds") and self._area_id(user_input) is None and covers.names_no_room(user_input.text):
            return self._speak(user_input, covers.WHICH_ROOM)
        if await self._is_about_the_home(user_input):
            # Not there, or not shown to a room. It doesn't say which
            ringing = reminder_words.while_ringing(user_input.text)  # "stop", with nothing to stop
            why = reminder_words.NOTHING_RINGING if ringing else WHAT_TO_DO if says_only_it(user_input.text) else NOT_FROM_HERE
            return self._speak(user_input, why)

        if pending and ask_first.half_an_answer(user_input.text):
            self._wait_for_yes(user_input, pending)
            return self._speak(
                user_input, ask_first.WAS_THAT_A_YES, listen=self._ticked(LISTEN)
            )
        return await self._ask_or_look_up(user_input)

    def _as_home_assistant_needs_it(self, user_input: ConversationInput) -> ConversationInput:
        """In words it knows, and from beside the TV if that's what it's about."""
        text = user_input.text
        text = a_scene(text, self._scene_names()) or reworded(text) or covers.reworded(text) or self._about_whats_on(text) or off_a_list(text) or text
        user_input = replace(user_input, text=text)
        beside = self._tvs.across_the_room(user_input.text, self._reach(user_input))
        return replace(user_input, satellite_id=beside, device_id=None) if beside else user_input

    def _scene_names(self) -> list[str]:
        """The scenes a room may run, by name."""
        states = map(self.hass.states.get, self._entry.options.get(CONF_SCENES, ()))
        return [state.name for state in states if state]

    async def _on_the_familys_list(self, user_input: ConversationInput, guard: RoomGuard) -> ConversationResult | None:
        """Home Assistant puts "the shopping list" on a list of its own, even when the home
        has picked another for the family's screen. Then nobody sees what was added."""
        screen = self._entry.options.get(CONF_SCREEN, {})
        picked = next(iter(screen.get(CONF_SCREEN_SHOPPING, ())), None)
        entry = er.async_get(self.hass).async_get(picked) if picked else None
        if picked is None or self.hass.states.get(picked) is None or (entry and entry.platform == "shopping_list"):
            return None
        said = self._as_home_assistant_needs_it(user_input)
        results = await get_agent_manager(self.hass).default_agent.async_recognize_intents(said, strict_intents_only=True)
        # It may see "the shopping list" as its own list, or as any list of that name
        result = next((each for each in results or () if each.intent.name in (*_ADD_SHOPPING, *_TICK_SHOPPING)), None)
        named = result.entities.get("name") if result else None
        if result is None or guard(result) or (named and not family.means_shopping(str(named.value))):
            return None
        item = str(result.entities["item"].value).strip()
        there = await read_from(self.hass, "todo", "get_items", picked, status=["needs_action"])
        if there is None:
            return self._speak(user_input, LIST_NOT_READ)
        waiting = {each["summary"].casefold(): each for each in there["items"]}
        if result.intent.name in _TICK_SHOPPING:
            if (found := waiting.get(item.casefold())) is None:
                return self._speak(user_input, NOT_ON_THE_LIST)
            # By its own number, or the milk that was ticked off last week is found first
            this_one = found.get("uid") or found["summary"]
            done = await self._change_list("update_item", picked, item=this_one, status="completed")
            return self._speak(user_input, f"Ticked off {found['summary']}." if done else LIST_NOT_SAVED)
        things = each_thing(item)
        for thing in things:
            thing = thing[:1].upper() + thing[1:]
            if thing.casefold() not in waiting and not await self._change_list("add_item", picked, item=thing):
                return self._speak(user_input, LIST_NOT_SAVED)
        return self._speak(user_input, f"Added {' and '.join(filter(None, (', '.join(things[:-1]), things[-1])))}.")

    async def _change_list(self, service: str, entity_id: str, **data: Any) -> bool:
        try:
            await self.hass.services.async_call("todo", service, {"entity_id": entity_id, **data}, blocking=True)
        except HomeAssistantError:
            return False
        return True

    async def _two_at_once(
        self, user_input: ConversationInput, chat_log: conversation.ChatLog, guard: RoomGuard
    ) -> ConversationResult | None:
        """"Turn on the lamp and the hall light." Both are looked at before either is
        done, so a room never does half of something it may not do."""
        parts = two_things(user_input.text)
        if parts is None:
            return None
        asked = [replace(user_input, text=part) for part in parts]
        agent = get_agent_manager(self.hass).default_agent
        here = []
        for part in asked:
            results = await agent.async_recognize_intents(part, strict_intents_only=True)
            alone = self._room_guard(user_input)
            dropped = [guard(result) | alone(result) for result in results]
            if not results or any(dropped) and not (alone.nothing_there and len(results) == 1):
                return None
            if not alone.nothing_there:
                here.append(part)
        if not here:
            return self._speak(user_input, covers.NO_BLINDS)
        response = None
        for part in here:  # "the blinds and the curtains", in a room that only has blinds
            response = await conversation.async_handle_intents(self.hass, part, chat_log, intent_filter=guard)
            if response is None or response.response_type is intent.IntentResponseType.ERROR:
                return self._speak(user_input, HALF_DONE)
        if self._listener(user_input):
            self._soften(response)
        return ConversationResult(response=response, conversation_id=user_input.conversation_id)

    async def _handle_urgent(
        self, user_input: ConversationInput, urgent: safety.Urgent
    ) -> ConversationResult:
        """Say who to call, and alert the chosen phones if it's the kind that
        should be. What was said goes no further than this."""
        settings = {
            **safety.defaults(self.hass.config.country),
            **self._entry.options.get(CONF_SAFETY, {}),
        }
        alert, room, now = None, self._room(user_input), self.hass.loop.time()
        just_told = now - self._alerted.get((urgent.kind, room), -SAME_ALERT) < SAME_ALERT
        if not just_told:
            self._tell_the_house(user_input, urgent, settings)
        if safety.should_alert(urgent, settings):
            if just_told:
                alert = safety.ALREADY
            else:
                title, message = safety.alert_words(urgent, room)
                alert = await async_alert(
                    self.hass, settings[safety.PHONES], title, message, quiet=safety.should_be_quiet(urgent)
                )
        # Even with no phone to tell, so "false alarm" makes sense to it. Never for harm
        if urgent.happening and urgent.kind != safety.HARM and alert not in (safety.FAILED, safety.ALREADY):
            self._alerted[(urgent.kind, room)] = now
        words = safety.words(urgent, settings, alert, child=bool(self._listener(user_input)) or None)
        return self._speak(user_input, safety.for_the_ear(words) if _origin(user_input) else words)

    def _tell_the_house(self, user_input: ConversationInput, urgent: safety.Urgent, settings: Mapping[str, Any]) -> None:
        """A fire that somebody has called out is said on every other speaker, as it is
        when a smoke alarm finds it."""
        here, kept = self._area_id(user_input), self._entry.options.get(CONF_CHILDREN, {})
        young = {*kept.get(CONF_YOUNGER, ()), *kept.get(CONF_OLDER, ())}
        for speaker in speakers(self.hass):
            words = safety.for_everyone(urgent, settings, self._room(user_input), child=speaker.area_id in young)
            if words and (here is None or speaker.area_id != here):
                self._say_later(speaker, words, sound=ALARM_SOUND, at_least=LIFE_AND_LIMB)

    def _say_later(self, speaker: Any, words: str, **how: Any) -> None:
        self.hass.async_create_background_task(async_say(self.hass, speaker, words, **how), "inglenook warning")

    def _call_it_off(self, user_input: ConversationInput) -> ConversationResult | None:
        """"False alarm", if something has just gone to the phones. They're told who said
        so and where, not that it's over, since it might not be them who said it."""
        now, room = self.hass.loop.time(), self._room(user_input)
        lately = {kind for (kind, _), at in self._alerted.items() if now - at < CAN_CALL_OFF}
        if not lately:
            return None
        self._alerted.clear()
        settings = {**safety.defaults(self.hass.config.country), **self._entry.options.get(CONF_SAFETY, {})}
        for phone in settings[safety.PHONES]:
            self.hass.async_create_background_task(
                async_keep_telling(self.hass, phone, *safety.false_alarm_words(room), PLAIN), "inglenook alert"
            )
        if settings[safety.SAY_ALOUD] and lately & {safety.FIRE, safety.GAS, safety.FUMES}:
            here = self._area_id(user_input)
            for speaker in speakers(self.hass):
                if here is None or speaker.area_id != here:
                    self._say_later(speaker, safety.CALLED_OFF)
        return self._speak(user_input, safety.told_it_was_false(bool(self._listener(user_input)), bool(settings[safety.PHONES])))

    def _remember_who_asked(self, user_input: ConversationInput, handled: intent.Intent | None) -> None:
        """Home Assistant runs a delayed command as though it had just been said, by
        nobody in particular. This one was a child's."""
        said = handled and handled.slots.get("conversation_command", {}).get("value")
        if said:
            now = self.hass.loop.time()
            self._childs_commands = {each: at for each, at in self._childs_commands.items() if now - at < A_DAY}
            self._childs_commands[(user_input.device_id, _as_heard(str(said)))] = now

    def _room(self, user_input: ConversationInput) -> str | None:
        """The room the speaker is in, if Home Assistant has been told."""
        area_id = self._area_id(user_input)
        area = area_id and ar.async_get(self.hass).async_get_area(area_id)
        return area.name if area else None

    def _reach(self, user_input: ConversationInput) -> tuple[str, ...]:
        """This room, then any that share its space."""
        return within_reach(self._area_id(user_input), self._entry.options)

    def _area_id(self, user_input: ConversationInput) -> str | None:
        device = user_input.device_id and dr.async_get(self.hass).async_get(user_input.device_id)
        return device.area_id if device else None

    def _listener(self, user_input: ConversationInput) -> str | None:
        """A child, or None if it could be anyone."""
        return _LISTENER.get()

    def _who_is_speaking(self, user_input: ConversationInput) -> str | None:
        """The room says first, then the voice, which can only make it gentler."""
        kept, origin = self._entry.options.get(CONF_CHILDREN, {}), _origin(user_input)
        _UNSURE.set(False)
        listener = manner.listener_in(
            self._area_id(user_input), kept.get(CONF_YOUNGER, ()), kept.get(CONF_OLDER, ())
        )
        if listener is None and origin:
            heard = heard_at(
                self.hass,
                user_input.device_id,
                kept.get(CONF_VOICE_SENSORS, ()),
                kept.get(CONF_YOUNGER_NAMES, ()),
                kept.get(CONF_OLDER_NAMES, ()),
            )
            _UNSURE.set(heard is None and has_a_sensor(self.hass, user_input.device_id, kept.get(CONF_VOICE_SENSORS, ())))
            listener = self._hearing.listener(origin, heard, self.hass.loop.time())
        at = self._childs_commands.get((user_input.device_id, _as_heard(user_input.text)))
        if listener is None and at is not None and self.hass.loop.time() - at < A_DAY:
            return manner.SOME_CHILD
        if origin and self._was_a_child.get(origin, False) != bool(listener):
            # A child and a grown-up never share a conversation
            self._was_a_child[origin] = bool(listener)
            self._forget(origin)
            self._asked_the_day.pop(origin, None)
            self._offered_to_watch.pop(origin, None)
            for waiting in (self._needs_a_time, self._which_one, self._to_say, self._just_set):
                waiting.pop(origin, None)
            self._last_said.pop(origin, None)
        return listener

    def _soften(self, response: intent.IntentResponse) -> None:
        """Home Assistant's own reply, for a child."""
        said = response.speech.get("plain", {}).get("speech", "")
        self._times_asked += 1
        if response.response_type is intent.IntentResponseType.ERROR:
            response.async_set_speech(manner.COULD_NOT)
        elif said and response.intent and manner.did_something(response.intent.intent_type):
            response.async_set_speech(manner.done_for_a_child(said, self._times_asked))

    async def _ask_or_look_up(self, user_input: ConversationInput) -> ConversationResult:
        """The last step before anything is sent."""
        text, options = user_input.text, self._entry.options
        if not self._speaker(user_input) and (stray := ask_first.reply_to_ask(text)):
            return self._speak(user_input, ask_first.LEFT_IT if stray == ask_first.NO else ask_first.LOST_TRACK)
        if not self._budget.any_left(dt_util.now().date()):
            return await self._look_up(user_input, None)  # says why, and sends nothing
        in_a_talk = bool((speaker := self._speaker(user_input)) and self._talks.shield(speaker))
        answering = in_a_talk and self._talks.asked_something(speaker)
        if not answering and (stray := ask_first.reply_to_ask(text)):
            return self._speak(
                user_input, ask_first.LEFT_IT if stray == ask_first.NO else ask_first.LOST_TRACK
            )
        if not answering and reminder_words.while_ringing(text):
            return self._speak(user_input, reminder_words.NOTHING_RINGING)
        # A name or a private word is only known to the shield
        kind = ask_first.kind_of(text, names_someone=self._shield(None).hide(text) != text)
        if self._listener(user_input) and kind in ask_first.SENSITIVE:
            return self._speak(user_input, manner.TELL_A_GROWN_UP)
        if self._listener(user_input) and in_a_talk and options.get(CONF_ASKING, ask_first.LEARN) == ask_first.LEARN and (
            kind not in (None, "facts", *options.get(CONF_ALWAYS, ()))
        ):
            # "How about football, then" isn't covered by a yes to something else
            return self._speak(user_input, manner.NEEDS_A_GROWN_UP)
        if self._listener(user_input) and kind in options.get(CONF_NEVER, ()):
            return self._speak(user_input, manner.ASK_A_GROWN_UP)
        if kind in options.get(CONF_NEVER, ()):
            return self._speak(user_input, ask_first.wont_words(kind))
        mode = options.get(CONF_ASKING, ask_first.LEARN)
        carrying_on = (
            in_a_talk
            and mode == ask_first.LEARN
            and kind not in ask_first.SENSITIVE
            and (ask_first.carries_on(text) or answering and ask_first.reply_to_ask(text) is not None)
        )
        always = frozenset(options.get(CONF_ALWAYS, ()))
        if carrying_on or not ask_first.needs_asking(kind, mode, always):
            return await self._look_up(user_input, kind)
        if self._listener(user_input):
            # A child can't agree to this. Only what a grown-up has allowed goes out
            return self._speak(user_input, manner.NEEDS_A_GROWN_UP)
        self._times_asked += 1
        self._wait_for_yes(user_input, ask_first.Pending(kind, text))
        return self._speak(
            user_input,
            ask_first.ask_words(kind, self._times_asked),
            listen=self._ticked(LISTEN),
        )

    def _wait_for_yes(self, user_input: ConversationInput, pending: ask_first.Pending) -> None:
        """Hold it, in memory, until it's answered or a minute has gone."""
        place = _waiting_place(user_input)
        self._take_pending(place)

        @callback
        def give_up(_now: datetime) -> None:
            self._pending.pop(place, None)

        self._pending[place] = (
            pending,
            async_call_later(self.hass, ask_first.WAIT_SECONDS, give_up),
        )

    @callback
    def _take_pending(self, place: str) -> ask_first.Pending | None:
        if (waiting := self._pending.pop(place, None)) is None:
            return None
        pending, cancel = waiting
        cancel()
        return pending

    async def _after_asking(
        self, user_input: ConversationInput, pending: ask_first.Pending, said: str
    ) -> ConversationResult:
        """They were asked, and this is the answer."""
        kind, agreed = pending.kind, said in (ask_first.YES, ask_first.ALWAYS)
        learning = self._entry.options.get(CONF_ASKING, ask_first.LEARN) == ask_first.LEARN
        can_learn = learning and kind in ask_first.TOPICS
        if pending.question is None:  # the offer to stop asking
            if agreed:
                self._learn(CONF_ALWAYS, kind)
                return self._speak(user_input, ask_first.learned_words(kind))
            return self._speak(user_input, KEEP_ASKING)
        if not agreed:
            if said == ask_first.NEVER and can_learn:
                self._learn(CONF_NEVER, kind)
                return self._speak(user_input, f"All right. {ask_first.wont_words(kind)}")
            return self._speak(user_input, ask_first.LEFT_IT)
        if said == ask_first.ALWAYS and can_learn:
            self._learn(CONF_ALWAYS, kind)
        question = replace(user_input, text=pending.question)
        offer = said == ask_first.YES and can_learn and self._time_to_offer(kind)
        return await self._look_up(question, kind, offer=offer)

    def _time_to_offer(self, kind: str) -> bool:
        """After the second yes to one kind of thing, and then not again."""
        self._yeses[kind] = self._yeses.get(kind, 0) + 1
        if self._yeses[kind] < ask_first.YESES_BEFORE_OFFERING or kind in self._offered:
            return False
        self._offered.add(kind)
        return True

    def _learn(self, where: str, kind: str) -> None:
        """Kept in the options, where the owner can see it and take it back."""
        options = dict(self._entry.options)
        for key in LEARNED:
            kept = [k for k in options.get(key, []) if k != kind]
            options[key] = [*kept, kind] if key == where else kept
        self.hass.config_entries.async_update_entry(self._entry, options=options)

    async def _look_up(
        self, user_input: ConversationInput, kind: str | None, *, offer: bool = False
    ) -> ConversationResult:
        """Send the question. Everything that has to be asked has been."""
        self._asked_the_day.pop(_origin(user_input), None)
        speaker = self._speaker(user_input)
        shield = self._shield(speaker)
        question = shield.hide(user_input.text)
        screen = board.screen_near(self.hass, self._reach(user_input))
        recipe = screen is not None and recipes.asked_for(user_input.text)
        reply = await answer(
            question,
            self._brain,
            self._budget,
            dt_util.now().date(),
            self._save_count,
            self._talks.earlier(speaker, question) if speaker else (),
            self._listener(user_input),
            recipe=recipe,
        )
        if speaker and reply.answered:
            self._remember(speaker, shield, question, reply)  # as it came, private words still hidden
        if recipe and reply.answered:
            if laid_out := recipes.read(shield.reveal(reply.text), reply.sites):
                board.async_put_up_recipe(self.hass, screen, laid_out)
                reply = replace(reply, text=recipes.on_screen(laid_out, child=bool(self._listener(user_input))))
            else:
                reply = replace(reply, text=in_plain_words(reply.text))
        words = shield.reveal(reply.spoken)
        if reply.answered:
            await self._keep_for_phones(user_input, words, kind)
        # It listens on only for a question of its own. A web page could have put one in the
        # answer, and that would open the microphone with nobody having asked for it
        asks = offer and reply.answered and not words.endswith("?") and bool(kind)
        if asks:
            self._wait_for_yes(user_input, ask_first.Pending(kind))
            words = f"{words} {ask_first.offer_words(kind)}"
        if reply.bad_key:
            self._entry.async_start_reauth(self.hass)
        return self._speak(user_input, words, listen=asks and self._ticked(LISTEN))

    async def _keep_for_phones(self, user_input: ConversationInput, words: str, kind: str | None) -> None:
        """For the adults' phones, if the owner has picked this room and nothing says no. Only
        what's looked up or worked out gets here: never a light, a timer, a refusal or anything
        safety answered."""
        if kind in ask_first.SENSITIVE:
            link_spoken.hush(self.hass)
        rooms, room = link_shared.rooms_kept(self.hass, self._entry.options), self._area_id(user_input)
        if spoken_rule.may_be_kept(
            user_input.text, words, kind, room=room, rooms=rooms, children=childrens_rooms(self._entry.options),
            child=bool(self._listener(user_input)), unsure=_UNSURE.get(), hushed=link_spoken.is_hushed(self.hass),
        ) and (area := ar.async_get(self.hass).async_get_area(room)):
            await link_shared.async_keep_spoken(self.hass, user_input.text, words, area.id, area.name)

    async def _forget_what_was_kept(self, user_input: ConversationInput) -> ConversationResult | None:
        """"Forget that", in a room whose questions are kept."""
        room = self._area_id(user_input)
        if not spoken_rule.asks_to_forget(user_input.text) or room not in link_shared.rooms_kept(self.hass, self._entry.options):
            return None
        self._forget(self._speaker(user_input))
        gone = await link_shared.async_forget_last_spoken(self.hass, room)
        return self._speak(user_input, spoken_rule.FORGOTTEN if gone else spoken_rule.NOTHING_KEPT)

    def _ticked(self, box: str) -> bool:
        return box in self._entry.options.get(CONF_CONTROLS, DEFAULT_CONTROLS)

    @property
    def _tvs(self) -> Finder:
        if self._finder is None:
            self._finder = Finder(self.hass)
        return self._finder

    async def _show_a_camera(self, user_input: ConversationInput) -> ConversationResult | None:
        """Put a camera the home has picked on a screen in the same room. Anything
        else about cameras goes on to be refused as usual."""
        screens, rooms = self.hass.data[SCREENS][self._entry.entry_id], self._reach(user_input)
        names = screens.names()
        area_id = next((room for room in rooms if screens.on_screen(room)), None)
        if area_id and cameras.asked_to_hide(user_input.text, names):
            await screens.hide(area_id)
            return self._speak(user_input, cameras.HIDDEN)
        camera = cameras.asked_to_see(user_input.text, names)
        if camera is None:
            return None
        area_id = next((room for room in rooms if screens.has_screen(room)), None)
        if self._listener(user_input) or area_id is None:
            return self._speak(user_input, ROOM_REFUSAL)
        name = self.hass.states.get(camera).name
        if await screens.show(camera, area_id):
            return self._speak(user_input, cameras.showing(name, screens.minutes))
        return self._speak(user_input, cameras.no_picture(name))

    async def _stop_ringing(self, user_input: ConversationInput) -> ConversationResult | None:
        """"Stop", "I'm up" or "snooze", while something is ringing in this room."""
        kept: reminders.Reminders = self.hass.data[reminders.REMINDERS]
        ringing = kept.ringing_near(self._reach(user_input))
        said = ringing and reminder_words.while_ringing(user_input.text)
        if not said:
            return None
        if said.do == reminder_words.SNOOZE:
            await kept.snooze(ringing, said.minutes)
            return self._speak(
                user_input, reminder_words.say_snoozed(said.minutes, child=bool(self._listener(user_input)))
            )
        await kept.stop(ringing)
        if asks_for_the_day(user_input.text):
            return None  # "good morning" stops it, and gets its answer too
        return self._speak(user_input, reminder_words.STOPPED)

    async def _remind(self, user_input: ConversationInput) -> ConversationResult | None:
        """Alarms and reminders. All kept at home, and none of it is ever sent."""
        now, place, child = dt_util.now(), _waiting_place(user_input), bool(self._listener(user_input))
        clock = self.hass.loop.time()
        until, waiting = self._needs_a_time.pop(place, (0.0, None))
        ask = reminder_words.asked(user_input.text, now)
        if ask is None and waiting and clock < until:
            if ask_first.reply_to_ask(user_input.text) == ask_first.NO:
                return self._speak(user_input, ask_first.LEFT_IT)
            if said := reminder_words.answer_to_what_time(user_input.text, now):
                ask = replace(waiting, said=said)
            elif reminder_words.sounds_like_when(user_input.text):
                self._needs_a_time[place] = (clock + OFFER_SECONDS, waiting)
                return self._speak(user_input, reminder_words.A_CLOCK_TIME, listen=self._ticked(LISTEN))
        if ask is None and (settled := await self._which_or_undo(user_input, now)):
            return settled
        if ask is None:
            return None
        if not self._ticked(ALARMS):
            return self._speak(user_input, reminder_words.ALARMS_OFF)
        area_id, kept = self._area_id(user_input), self.hass.data[reminders.REMINDERS]
        if area_id is None:
            return self._speak(user_input, reminder_words.NO_SPEAKER)
        here = kept.in_rooms([area_id])
        shown = [each.shown() for each in here]
        if ask.do == reminder_words.LIST:
            return self._speak(user_input, reminder_words.say_list(ask.kind, shown, now, child=child))
        if ask.do == reminder_words.CANCEL:
            meant = reminder_words.matching(ask, shown, now)
            if not meant:
                return self._speak(user_input, reminder_words.say_none(ask))
            if len(meant) > 1 and not ask.every:
                self._which_one[place] = (clock + OFFER_SECONDS, [here[n] for n in meant])
                which = reminder_words.say_which(ask, [shown[n] for n in meant], now)
                return self._speak(user_input, which, listen=self._ticked(LISTEN))
            await kept.remove([here[n] for n in meant])
            gone = shown[meant[0]] if len(meant) == 1 else None
            return self._speak(user_input, reminder_words.say_cancelled(ask, gone, now, child=child))
        if not fit_to_say(f"{ask.who} {ask.what}"):
            return self._speak(user_input, NOT_ALOUD)
        if not speakers(self.hass, self._reach(user_input)):
            return self._speak(user_input, reminder_words.CANNOT_RING)
        if (at := reminder_words.moment(ask, now)) is None:
            # Nothing was said, or it has been and gone, or it isn't enough to go on
            self._needs_a_time[place] = (self.hass.loop.time() + OFFER_SECONDS, ask)
            gone = ask.said is not None and "hour" in ask.said.seen
            return self._speak(user_input, reminder_words.GONE if gone else reminder_words.WHAT_TIME, listen=self._ticked(LISTEN))
        if kept.is_full():
            return self._speak(user_input, reminder_words.TOO_MANY)
        days = ask.said.days if ask.said else ()
        item = reminders.new(ask.kind, at, area_id, days=days, what=ask.what, who=ask.who, child=child)
        await kept.add(item)
        self._just_set[place] = (clock + OFFER_SECONDS, item)
        return self._speak(user_input, reminder_words.say_set(ask, at, now, child=child))

    async def _which_or_undo(self, user_input: ConversationInput, now: datetime) -> ConversationResult | None:
        """The answer to "Which one?", or "cancel that" straight after setting one."""
        place, clock, child = _waiting_place(user_input), self.hass.loop.time(), bool(self._listener(user_input))
        kept = self.hass.data[reminders.REMINDERS]
        until, items = self._which_one.pop(place, (0.0, []))
        if items and clock < until:
            if ask_first.reply_to_ask(user_input.text) == ask_first.NO:
                return self._speak(user_input, ask_first.LEFT_IT)
            shown = [item.shown() for item in items]
            if meant := reminder_words.which_one(user_input.text, shown, now):
                await kept.remove([items[n] for n in meant])
                gone = shown[meant[0]] if len(meant) == 1 else None
                ask = reminder_words.Asked(reminder_words.CANCEL, items[0].kind)
                return self._speak(user_input, reminder_words.say_cancelled(ask, gone, now, child=child))
        until, item = self._just_set.pop(place, (0.0, None))
        if item and clock < until and reminder_words.takes_it_back(user_input.text):
            await kept.remove([item])
            return self._speak(user_input, reminder_words.TAKEN_BACK)
        return None

    async def _announce(self, user_input: ConversationInput) -> ConversationResult | None:
        """"Tell everyone dinner's ready", on the other speakers. It never leaves the home."""
        areas = {area.name: area.id for area in ar.async_get(self.hass).async_list_areas()}
        told, place = self._message(user_input), _waiting_place(user_input)
        until, waiting = self._to_say.pop(place, (0.0, None))
        if told is None and waiting and self.hass.loop.time() < until:
            if ask_first.reply_to_ask(user_input.text) == ask_first.NO:
                return self._speak(user_input, ask_first.LEFT_IT)
            if not asks_for_forbidden(user_input.text):
                said = message_words.question(user_input.text) if waiting.asks else announce_words.worded(user_input.text)
                told = replace(waiting, words=said)
        if told is None:
            return None
        if not self._ticked(ANNOUNCE):
            return self._speak(user_input, announce_words.ANNOUNCE_OFF)
        if told.answers and not told.rooms:
            return self._speak(user_input, message_words.NOTHING_TO_ANSWER)
        if told.unknown:
            return self._speak(user_input, announce_words.NOT_A_ROOM)
        if not told.words:
            self._to_say[place] = (self.hass.loop.time() + OFFER_SECONDS, told)
            return self._speak(user_input, announce_words.WHAT_TO_SAY, listen=self._ticked(LISTEN))
        if not fit_to_say(told.words):
            return self._speak(user_input, NOT_ALOUD)
        if not_passed_on(told.words) or not_passed_on(told.raw):
            return self._speak(user_input, ROOM_REFUSAL)
        child = bool(self._listener(user_input))
        now, here = self.hass.loop.time(), self._area_id(user_input)
        # An answer counts against its own room, or a busy evening could stop anyone replying
        lately = self._answered.setdefault(here, []) if told.answers else self._announced
        lately[:] = [when for when in lately if now - when < ANNOUNCE_WITHIN]
        if len(lately) >= MOST_ANNOUNCEMENTS:
            return self._speak(user_input, announce_words.TOO_OFTEN)
        quiet = quiet_times(self._entry.options)
        # A grown-up may still speak to one room by name. A child can't wake another
        if child and not told.answers and told.rooms and quiet.now(dt_util.now().time()) and here not in told.rooms and quiet.rooms.issuperset(told.rooms):
            return self._speak(user_input, message_words.QUIET_THERE)
        resting = quiet.rooms if quiet.now(dt_util.now().time()) and not told.rooms else frozenset()
        # Not back to whoever is saying it
        could = [
            speaker for speaker in speakers(self.hass, told.rooms or None)
            if is_there(self.hass, speaker) and (told.rooms or here is None or speaker.area_id != here)
        ]
        chosen = [speaker for speaker in could if speaker.area_id not in resting]
        if not chosen:
            return self._speak(user_input, announce_words.NOWHERE)
        lately.append(now)
        words = announce_words.as_said(told.words, self._room(user_input))
        if told.asks or told.answers:
            words = message_words.prefixed(told.words, self._room(user_input), asks=told.asks, answers=told.answers)
        telling = [
            self.hass.async_create_background_task(async_say(self.hass, speaker, words), "inglenook announcement")
            for speaker in chosen
        ]
        # A failure shows at once. Otherwise it's still talking, and there's no need to wait
        done, talking = await asyncio.wait(telling, timeout=ANNOUNCE_WAIT)
        if not talking and not any(task.result() for task in done):
            return self._speak(user_input, announce_words.NOT_HEARD)
        if here:  # each of those rooms can answer this one for a few minutes
            heard_it = [speaker for speaker, task in zip(chosen, telling) if task in talking or task.result()]
            self._messages |= {each.area_id: (now + REPLY_WITHIN, here) for each in heard_it if each.area_id and each.area_id != here}
        names = {area_id: name for name, area_id in areas.items()}
        if told.answers:
            return self._speak(user_input, message_words.say_answered(names.get(told.rooms[0], ""), child=child))
        left_out = sorted({names.get(s.area_id, "") for s in could if s not in chosen} - {""})
        if told.asks and not left_out:
            return self._speak(user_input, message_words.say_sent(told, child=child))
        return self._speak(user_input, announce_words.say_done(told, left_out, child=child))

    def _message(self, user_input: ConversationInput) -> announce_words.Announcement | None:
        """An announcement, a message to one room, or an answer to the last one."""
        text, areas = user_input.text, {area.name: area.id for area in ar.async_get(self.hass).async_list_areas()}
        people = everyone(self.hass, self._entry.options)
        if told := message_words.asked(text, areas, people) or announce_words.asked(text, areas, people):
            return told
        if (reply := message_words.replied(text)) is None:
            return None
        words, sure = reply
        here, now = self._area_id(user_input), self.hass.loop.time()
        until, sender = self._messages.get(here or "", (0.0, ""))
        known = bool(sender) and now < until
        if not known and not sure:
            return None
        return announce_words.Announcement(words, (sender,) if known else (), answers=True, raw=words)

    def _urgent_in_a_message(self, user_input: ConversationInput) -> safety.Urgent | None:
        """"Tell the kitchen help me." The words are looked at by themselves, because that's
        somebody calling for help and not a message to pass on."""
        told = self._message(user_input)
        if told is None:
            return None
        # "Help" on its own is somebody asking what this can do. Sent to a room, it isn't
        return safety.spot("help me" if _as_heard(told.raw) == "help" else told.raw)

    def _turn_the_recipe(self, user_input: ConversationInput) -> ConversationResult | None:
        """"Next step", from the recipe that's up in this room. Nothing is sent."""
        found = board.cooking_near(self.hass, self._reach(user_input))
        if found is None:
            return None
        area_id, cooking = found
        if recipes.asked_to_close(user_input.text):
            board.async_put_up_recipe(self.hass, area_id, None)
            return self._speak(user_input, recipes.CLOSED)
        said = recipes.turned(user_input.text, cooking, child=bool(self._listener(user_input)))
        if said is None:
            return None
        board.async_show_recipe(self.hass, area_id)
        return self._speak(user_input, said)

    def _turn_the_page(self, user_input: ConversationInput) -> ConversationResult | None:
        """The family's screen in this room. It shows what anyone in the room can see
        by touching it, so a child may ask too."""
        page = pages.asked_for_page(user_input.text)
        if page is None or not board.is_on(self.hass):
            return None
        if page == "pinned" and not board.has_pins(self.hass):
            return self._speak(user_input, pages.NO_PINS)
        if board.async_turn_page(self.hass, self._reach(user_input), page):
            return self._speak(user_input, pages.turned_to(page))
        return self._speak(user_input, pages.NO_SCREEN)

    async def _answer_about_tv(self, user_input: ConversationInput) -> ConversationResult | None:
        """Apps and films, going by what this home's own TVs say they have."""
        asked = watch.asked_for(user_input.text, self._tvs.places())
        if asked is None:
            return None
        if asks_for_forbidden(user_input.text):
            return self._speak(user_input, ROOM_REFUSAL)
        players = self._tvs.around(asked.where, self._reach(user_input))
        if asked.kind == "open":
            return await self._open_or_play(user_input, players, asked)
        if asked.kind == "suggest" and not self._listener(user_input):
            having = self._tvs.with_films(asked.where, self._reach(user_input))
            films = {f.title: (p, f) for p in reversed(having) for f in await self._tvs.films(p)}
            chosen = random.sample(sorted(films), min(3, len(films)))
            if chosen:
                return self._offer(user_input, watch.suggestion(chosen), {t: films[t] for t in chosen})
            return None  # nothing here to choose from, so it can offer to look it up
        return await self._whats_there(user_input, players, asked)

    def _may_open(self, app: str) -> bool:
        """Never a camera or a shop. A child gets only what a grown-up picked."""
        if not watch.allowed_from_a_room(app):
            return False
        if not _LISTENER.get():
            return True
        chosen = self._entry.options.get(CONF_CHILDREN, {}).get(CONF_CHILD_APPS, ())
        return app.casefold() in {name.casefold() for name in chosen}

    async def _whats_there(
        self, user_input: ConversationInput, players: list[Player], asked: watch.Asked
    ) -> ConversationResult | None:
        child = bool(self._listener(user_input))
        for player in players:
            apps = {a.name: (player, a) for a in await self._tvs.apps(player) if self._may_open(a.name)}
            if apps:
                words = watch.there(list(apps), player.name, child=child)
                return self._offer(user_input, words, apps, listen=child)
        if asked.kind == "suggest":
            return None
        return self._speak(user_input, manner.ASK_A_GROWN_UP if child else NO_TV)

    async def _open_or_play(
        self, user_input: ConversationInput, players: list[Player], asked: watch.Asked
    ) -> ConversationResult | None:
        child = bool(self._listener(user_input))
        everything = [(player, app) for player in players for app in await self._tvs.apps(player)]
        names = watch.matching(asked.what, [app.name for _, app in everything])
        if names and not asked.where and self._is_another_device(asked.what):
            return None  # "turn on the lamp" is for the lamp, whatever a TV has
        allowed = [name for name in names if self._may_open(name)]
        if names and not allowed:
            return self._speak(user_input, manner.ASK_A_GROWN_UP if child else ROOM_REFUSAL)
        having = [(player, app) for player, app in everything if app.name in allowed]
        if len(allowed) > 1:
            offered = {app.name: (player, app) for player, app in reversed(having)}
            return self._offer(user_input, watch.which(allowed), {n: offered[n] for n in allowed})
        if len(having) > 1:
            tvs = {player.name: (player, app) for player, app in having}
            return self._offer(user_input, watch.which_tv(list(tvs)), tvs)
        if having:
            return await self._start(user_input, *having[0])

        libraries = self._tvs.with_films(asked.where, self._reach(user_input))
        known = any(self._tvs.knows_film(player, asked.what) for player in libraries)
        if child and (asked.a_film or known):
            # Players don't say a film's age rating, so none can be ruled in
            return self._speak(user_input, manner.ASK_A_GROWN_UP)
        maybe = asked.maybe and any(not player.is_a_speaker for player in players)
        if child or not (asked.a_film or known or maybe):
            return None  # not one of ours: a song, perhaps, or a door
        if found := await self._find_film(user_input, libraries, asked):
            return found
        if not asked.a_film:
            return None  # it may be music
        for player in libraries:
            if not player.awake and not self._tvs.has_been_read(player):
                if tried := await self._open_and_look(user_input, player, asked):
                    return tried
        if not players and not libraries:
            return self._speak(user_input, NO_TV)
        apps = [
            name
            for name in dict.fromkeys(app.name for _, app in everything)
            if self._may_open(name) and not self._tvs.can_see_inside(name, libraries)
        ]
        return self._speak(user_input, watch.cannot_find(asked.what, apps))

    async def _find_film(
        self, user_input: ConversationInput, libraries: list[Player], asked: watch.Asked
    ) -> ConversationResult | None:
        """Play it, or ask which film or which TV."""
        by_tv: dict[str, tuple[Player, list[Film]]] = {}
        for player in libraries:
            if films := await self._tvs.find_film(player, asked.what):
                by_tv.setdefault(self._tvs.spoken_name(player), (player, films))
        if not by_tv:
            return None
        player, films = next(iter(by_tv.values()))
        if len(films) > 1:
            titles = {film.title: (player, film) for film in films[:6]}
            return self._offer(user_input, watch.which(list(titles)), titles)
        in_rooms = {having.area_id for having, _ in by_tv.values()}
        if len(by_tv) > 1 and len(in_rooms) > 1:
            tvs = {name: (having, found[0]) for name, (having, found) in by_tv.items()}
            return self._offer(user_input, watch.which_tv(list(tvs)), tvs)
        return await self._start(user_input, player, films[0])

    async def _open_and_look(
        self, user_input: ConversationInput, player: Player, asked: watch.Asked
    ) -> ConversationResult | None:
        """This library is away because its app is closed, and it has never been read.
        Open the app, then look."""
        way_in = await self._tvs.way_in(player)
        if way_in is None or not self._may_open(way_in[1].name):
            return None
        tv, app = way_in
        if not await self._tvs.open(tv, app):
            return self._speak(user_input, watch.could_not(tv.name))
        if not await self._tvs.appears(player):
            return self._speak(user_input, watch.opened_only(app.name, tv.name))
        return await self._find_film(user_input, [replace(player, awake=True)], asked)

    async def _start_film(self, player: Player, film: Film) -> str:
        """Play it, opening the library's app first if that's what it takes."""
        name = self._tvs.spoken_name(player)
        if not player.awake:
            way_in = await self._tvs.way_in(player)
            if way_in is None or not self._may_open(way_in[1].name) or not await self._tvs.open(*way_in):
                return watch.could_not(name)
            if not await self._tvs.appears(player):
                return watch.opened_only(way_in[1].name, name)
        done = await self._tvs.play(player, film)
        return watch.playing(film.title, name) if done else watch.could_not(name)

    async def _start(
        self, user_input: ConversationInput, player: Player, thing: App | Film
    ) -> ConversationResult:
        if isinstance(thing, Film):
            return self._speak(user_input, await self._start_film(player, thing))
        child = bool(self._listener(user_input))
        words = watch.opening(thing.name, player.name, child=child)
        if not await self._tvs.open(player, thing):
            words = manner.COULD_NOT if child else watch.could_not(player.name)
        return self._speak(user_input, words)

    def _offer(
        self, user_input: ConversationInput, words: str, offered: Offered, *, listen: bool = True
    ) -> ConversationResult:
        """Say what there is, and remember it, so "the second one" works."""
        until = self.hass.loop.time() + OFFER_SECONDS
        self._offered_to_watch[_waiting_place(user_input)] = (until, offered)
        return self._speak(user_input, words, listen=listen and self._ticked(LISTEN))

    async def _chose(self, user_input: ConversationInput) -> ConversationResult | None:
        """Was this an answer to what was just offered?"""
        until, offered = self._offered_to_watch.pop(_waiting_place(user_input), (0.0, {}))
        if not offered or self.hass.loop.time() > until:
            return None
        if ask_first.reply_to_ask(user_input.text) == ask_first.NO:
            return self._speak(user_input, ask_first.LEFT_IT)
        if (name := watch.picked(user_input.text, list(offered))) is None:
            return None
        player, thing = offered[name]
        # Checked again, in case a child is answering what a grown-up was asked
        if isinstance(thing, App) and not self._may_open(thing.name):
            return self._speak(user_input, ROOM_REFUSAL)
        if isinstance(thing, Film) and self._listener(user_input):
            return self._speak(user_input, manner.ASK_A_GROWN_UP)
        return await self._start(user_input, player, thing)

    async def _music_for_a_child(self, user_input: ConversationInput) -> ConversationResult | None:
        """Music by name, if a grown-up has allowed it, and only ever music."""
        if not (
            self._listener(user_input)
            and self._ticked("play_by_name")
            and self._entry.options.get(CONF_CHILDREN, {}).get(CONF_CHILD_MUSIC)
            and not asks_for_forbidden(user_input.text)
        ):
            return None
        if wanted := music_words.asked_for(user_input.text, self._rooms_and_players()):
            if wanted.kind in (music_words.RADIO, music_words.SOMETHING) and self._has_its_own_name(user_input.text):
                return None  # "turn on the music", when that's what something is called
        elif found := watch.music_to_play(user_input.text, self._tvs.places()):
            wanted = music_words.Wanted(music_words.MUSIC, found[0], where=found[1])
        else:
            return None
        return await self._find_and_play(user_input, wanted, True)

    def _is_another_device(self, name: str) -> bool:
        name = name.removeprefix("the ")
        return any(
            watch.plain(state.name).removeprefix("the ") == name
            for state in self.hass.states.async_all()
            if state.domain not in ("media_player", *_NOT_THINGS)
        )

    async def _answer_at_home(self, user_input: ConversationInput) -> ConversationResult | None:
        """Greetings and the day ahead. This returns before any model is reached,
        and what it says never joins a talk."""
        now, origin = self.hass.loop.time(), _origin(user_input)
        child = bool(self._listener(user_input))
        just_asked = now - self._asked_the_day.get(origin, -KEEP_SECONDS) < KEEP_SECONDS
        asked = asks_for_the_day(user_input.text, just_asked=just_asked)
        if asked and self._ticked(DAY):
            today = dt_util.now()
            household = await async_read(
                self.hass,
                today,
                self._calendars(),
                self._entry.options.get(CONF_LISTS, ()),
                tomorrow=asked.tomorrow,
            )
            shared = link_shared.shared(self.hass, today.date())
            shared.into_the_day(household, today.date() + timedelta(days=asked.tomorrow))
            if origin:
                self._asked_the_day[origin] = now
            report = day_report(household, today, tomorrow=asked.tomorrow, greeting=asked.greeting, child=child) + shared.words(child)
            return self._speak(user_input, report, ask=anything_else(today.date(), child=child))
        if asked and not asked.greeting:
            return self._speak(user_input, DAY_OFF)
        if said := courtesy(user_input.text, self._attr_name, child=child, looks_up=self._looks_things_up()):
            if said.goodbye:
                self._forget(self._speaker(user_input))
            return self._speak(user_input, said.text, ask=said.ask)
        if said := little_thing(user_input.text, dt_util.now().date()):
            return self._speak(user_input, said)
        return await self._answer_about_the_family(user_input, just_asked)

    def _looks_things_up(self) -> bool:
        options = self._entry.options
        return bool(self._entry.data.get(CONF_API_KEY) and self._ticked(QUESTIONS) and options.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT))

    def _calendars(self) -> list[str]:
        """The same ones, whichever day is asked about."""
        options = self._entry.options
        return list(dict.fromkeys([*options.get(CONF_CALENDARS, ()), *options.get(CONF_SCREEN, {}).get(CONF_SCREEN_CALENDARS, ())]))

    async def _answer_about_the_family(
        self, user_input: ConversationInput, just_asked: bool
    ) -> ConversationResult | None:
        """From the calendars and lists the home picked, or not at all."""
        now, options = dt_util.now(), self._entry.options
        today, screen = now.date(), options.get(CONF_SCREEN, {})
        chores, shopping = screen.get(CONF_SCREEN_CHORES, []), screen.get(CONF_SCREEN_SHOPPING, [])
        lists = list(dict.fromkeys([*options.get(CONF_LISTS, ()), *chores, *shopping]))
        calendars = self._calendars()
        called = {each: state.name for each in lists if (state := self.hass.states.get(each))}
        names, shared = everyone(self.hass, options), link_shared.shared(self.hass, today)
        quiet = shared.words(bool(self._listener(user_input)))
        asked = family.asked(user_input.text, today, names=names, lists=called.values(), just_asked=just_asked)
        if asked is None:
            return None
        if asked.what == family.PRIVATE:
            return self._speak(user_input, ROOM_REFUSAL)
        if asked.what in (family.COUNT, family.WHEN) and not asked.sure and (day := family.fixed_day(asked.about, today)):
            if asked.what == family.WHEN:
                return self._speak(user_input, family.say_which_day(day, today, asked.about))
            return self._speak(user_input, family.say_count(day, today, asked.about, asked.weeks))
        if asked.what == family.NO_SUCH_DAY:
            return self._speak(user_input, family.NOT_A_DAY)
        if asked.what == family.COUNT and not asked.sure and (at := time_of_day(asked.about, now)):
            return self._speak(user_input, say_how_long(at, now))
        if not self._ticked(DAY):
            return self._speak(user_input, DAY_OFF) if asked.sure else None
        if asked.what == family.LIST:
            groups = {"chores": [called.get(c) for c in chores], "shopping": [called.get(s) for s in shopping]}
            there = await async_lists(self.hass, lists)
            shared.into_lists(there, groups)
            return self._speak(user_input, family.say_list(asked, there, groups) + quiet)
        if asked.what == family.MEALS:
            if not (menus := screen.get(CONF_SCREEN_MEALS, [])) and not shared.has_meals:
                return self._speak(user_input, NO_MEALS)
            meals = await async_events(self.hass, menus, asked.days.first, asked.days.last)
            return self._speak(user_input, family.say_meals(asked, None if meals is None else shared.with_meals([m for _, m in meals])) + quiet)
        if not calendars and not shared.any:
            return self._speak(user_input, DAY_OFF) if asked.sure else None
        if asked.what == family.DAYS:
            if origin := _origin(user_input):
                self._asked_the_day[origin] = self.hass.loop.time()
            events = shared.with_events(await async_events(self.hass, calendars, asked.days.first, asked.days.last), asked.days.first, asked.days.last)
            return self._speak(user_input, family.say_days(asked, events) + quiet)
        if asked.what == family.WHO:
            events = shared.with_events(await async_events(self.hass, calendars, asked.days.first, asked.days.last), asked.days.first, asked.days.last)
            found = family.say_who(asked, events, names)
            return self._speak(user_input, found) if found else None
        ahead = family.LOOK_FAR if asked.what == family.COUNT else family.LOOK_AHEAD
        events = shared.with_events(await async_events(self.hass, calendars, today, today + timedelta(days=ahead)), today, today + timedelta(days=ahead))
        said = family.say_when(asked, events, now)
        if said is family.GIVES_AWAY:
            return self._speak(user_input, ROOM_REFUSAL)
        return self._speak(user_input, said) if said else None

    def _speaker(self, user_input: ConversationInput) -> str | None:
        """Which speaker this came from, if it may have follow-up questions. With
        no way to tell, every question stands alone."""
        if not self._ticked(FOLLOW_UPS):
            return None
        return _origin(user_input) or None

    def _remember(self, speaker: str, shield: Shield, question: str, reply: Reply) -> None:
        """Keep this for a follow-up, and forget the talk once it goes quiet."""
        if cancel := self._forget_later.pop(speaker, None):
            cancel()
        self._talks.remember(speaker, shield, Turn(question, reply.text))

        @callback
        def forget(_now: datetime) -> None:
            self._forget(speaker)

        self._forget_later[speaker] = async_call_later(self.hass, KEEP_SECONDS, forget)

    @callback
    def _forget(self, speaker: str | None) -> None:
        if speaker is None:
            return
        if cancel := self._forget_later.pop(speaker, None):
            cancel()
        self._talks.forget(speaker)

    def _shield(self, speaker: str | None) -> Shield:
        """Hides what this home keeps about its people. It's new for each question,
        unless this speaker is in the middle of a talk."""
        people = everyone(self.hass, self._entry.options)
        places = [state.name for state in self.hass.states.async_all("zone")]
        words = list(self._entry.options.get(CONF_PRIVATE_WORDS, ()))
        # "Rowan Cottage" would find the house. "Home" and "London" wouldn't
        if len((called := self.hass.config.location_name).split()) > 1:
            words.append(called)
        if speaker and (shield := self._talks.shield(speaker)):
            shield.know(people, places, words)
            return shield
        return Shield(people, places, words)

    async def _is_about_the_home(self, user_input: ConversationInput) -> bool:
        """The last check before a model: a home request that wasn't recognised
        the first time, such as one naming a hidden lock."""
        areas = {area.name.casefold() for area in ar.async_get(self.hass).async_list_areas()}
        things = {
            state.name
            for state in self.hass.states.async_all()
            if state.domain not in _NOT_THINGS and state.name.casefold() not in areas
        }
        if names_a_device(user_input.text, things):
            return True
        agent = get_agent_manager(self.hass).default_agent
        # The added space matters. Home Assistant caches by exact text, and after
        # the miss in step 1 it would answer "nothing" from that cache without
        # looking at hidden devices (seen in 2026.12.2).
        again = replace(user_input, text=f"{without_lead_in(user_input.text)} ")
        results = await agent.async_recognize_intents(again)
        return any(
            is_home_request(
                result,
                command=sounds_like_a_command(user_input.text),
                is_place=self._is_place,
            )
            for result in results
        )

    async def _save_count(self) -> None:
        """Keep the day's count, so a restart doesn't reset it. Only a date and a
        number are kept, never a question."""
        await self._store.async_save(
            {"day": self._budget.day.isoformat(), "used": self._budget.used}
        )

    def _speak(
        self, user_input: ConversationInput, text: str, *, ask: str = "", listen: bool = False
    ) -> ConversationResult:
        """Say this. `ask` is added, and answered without a wake word, only if the
        owner has ticked the box for listening on."""
        if self._listener(user_input):
            text, ask = manner.for_a_child(text), manner.for_a_child(ask)
        if ask and self._ticked(LISTEN):
            text, listen = f"{text} {ask}", True
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(text)
        return ConversationResult(
            response=response,
            conversation_id=user_input.conversation_id,
            continue_conversation=listen,
        )
