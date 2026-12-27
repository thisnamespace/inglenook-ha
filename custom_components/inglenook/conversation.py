"""The Inglenook conversation entity.

Nothing is done at all if the voice assistant hears or speaks through a cloud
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
  5. What is left is a general question. The words alone go to a model,
     with private ones swapped for aliases, up to a daily limit. If follow-up
     questions are ticked, the last few from the same speaker go too.

Every request this entity sees comes from a room-class satellite; the private,
per-person half lives in the app, not here.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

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
from homeassistant.helpers import area_registry as ar, intent
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.httpx_client import get_async_client
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .brain import Brain, DailyBudget, Reply, Search, answer, anthropic_brain
from .const import (
    CONF_API_KEY,
    CONF_BLOCKED_SITES,
    CONF_CALENDARS,
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    CONF_CONTROLS,
    CONF_DAILY_LIMIT,
    CONF_LISTS,
    CONF_MODEL,
    CONF_NAME,
    CONF_PRIVATE_WORDS,
    CONF_SCENES,
    DEFAULT_DAILY_LIMIT,
    DEFAULT_MODEL,
    MODELS,
    count_store_key,
)
from .controls import DAY, DEFAULT_CONTROLS, FOLLOW_UPS, LISTEN, QUESTIONS, WEB_SEARCH
from .convert import convert
from .day import anything_else, day_report
from .follow_ups import KEEP_SECONDS, FollowUps, Turn
from .household import async_read
from .persona import DEFAULT_NAME, asks_for_the_day, courtesy, without_name
from .place_rule import Config, Place, ROOM_REFUSAL, valid_band
from .routing import (
    RoomGuard,
    asks_for_forbidden,
    decide_after_local,
    is_home_request,
    names_a_device,
    sounds_like_a_command,
    without_lead_in,
)
from .scenes import unsafe_scenes
from .shield import Shield
from .voice import NOT_AT_HOME, async_speech_is_at_home


DAY_OFF = "I can't see the calendar from here. It can be switched on in Inglenook's settings"

# People and places are the shield's job. The rest aren't things in the home.
_NOT_THINGS = frozenset({"person", "zone", "weather", "sun", "conversation"})


def _origin(user_input: ConversationInput) -> str:
    return user_input.satellite_id or user_input.device_id or ""


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Inglenook conversation entity from a config entry."""
    store: Store[dict] = Store(hass, 1, count_store_key(entry.entry_id))
    kept = await store.async_load() or {}
    ticked = QUESTIONS in entry.options.get(CONF_CONTROLS, DEFAULT_CONTROLS)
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
                api_key=entry.data[CONF_API_KEY], http_client=http_client
            ),
            search,
            model if model in MODELS else DEFAULT_MODEL,
            entry.options.get(CONF_NAME) or DEFAULT_NAME,
        )

    http_client = get_async_client(hass)
    return await hass.async_add_executor_job(create)


class InglenookConversationEntity(ConversationEntity):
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
        self._talks = FollowUps()
        self._forget_later: dict[str, CALLBACK_TYPE] = {}

    async def async_will_remove_from_hass(self) -> None:
        for speaker in list(self._forget_later):
            self._forget(speaker)

    @property
    def supported_languages(self) -> str:
        return "*"

    def _config(self) -> Config:
        """Build the place-rule Config from the options.

        Heating stays off voice until a sensible band is set. The band is in
        Celsius, so it stays off too if Home Assistant works in Fahrenheit.
        Scenes are checked again here, since one can be edited after it's picked.
        """
        opts = self._entry.options
        band = None
        if self.hass.config.units.temperature_unit == UnitOfTemperature.CELSIUS:
            band = valid_band(opts.get(CONF_CLIMATE_MIN), opts.get(CONF_CLIMATE_MAX))
        return Config(
            climate_band=band,
            controls=frozenset(opts.get(CONF_CONTROLS, DEFAULT_CONTROLS)),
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
        if not await async_speech_is_at_home(self.hass, self.entity_id):
            return self._speak(user_input, NOT_AT_HOME)
        if at_home := await self._answer_at_home(user_input):
            return at_home

        config = self._config()
        guard = RoomGuard(
            place=Place.ROOM,
            config=config,
            resolve_targets=self._resolve_targets,
            is_place=self._is_place,
        )

        try:
            response = await conversation.async_handle_intents(
                self.hass, user_input, chat_log, intent_filter=guard
            )
        except intent.UnknownIntent:
            # Allowed, but nothing here handles it: the weather, say, in a home
            # with no forecast. Nothing has been done, so carry on.
            response = None
        if response is not None:
            handled = response.intent
            if handled is not None and handled.intent_type == intent.INTENT_NEVERMIND:
                self._forget(self._speaker(user_input))
            return ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )

        decision = decide_after_local(False, guard)
        if decision == "refuse":
            return self._speak(user_input, ROOM_REFUSAL)

        if sum_done := convert(user_input.text, uk=self.hass.config.country != "US"):
            return self._speak(user_input, sum_done)

        if await self._is_about_the_home(user_input):
            return self._speak(user_input, ROOM_REFUSAL)

        self._asked_the_day.pop(_origin(user_input), None)
        speaker = self._speaker(user_input)
        shield = self._shield(speaker)
        question = shield.hide(user_input.text)
        reply = await answer(
            question,
            self._brain,
            self._budget,
            dt_util.now().date(),
            self._save_count,
            self._talks.earlier(speaker, question) if speaker else (),
        )
        if speaker and reply.answered:
            self._remember(speaker, shield, question, reply)
        asks = bool(speaker) and reply.answered and reply.spoken.endswith("?")
        return self._speak(
            user_input, shield.reveal(reply.spoken), listen=asks and self._ticked(LISTEN)
        )

    def _ticked(self, box: str) -> bool:
        return box in self._entry.options.get(CONF_CONTROLS, DEFAULT_CONTROLS)

    async def _answer_at_home(self, user_input: ConversationInput) -> ConversationResult | None:
        """Greetings and the day ahead. This returns before any model is reached,
        and what it says never joins a talk."""
        now, origin = self.hass.loop.time(), _origin(user_input)
        asked = asks_for_the_day(
            user_input.text,
            just_asked=now - self._asked_the_day.get(origin, -KEEP_SECONDS) < KEEP_SECONDS,
        )
        if asked and self._ticked(DAY):
            today = dt_util.now()
            household = await async_read(
                self.hass,
                today,
                self._entry.options.get(CONF_CALENDARS, ()),
                self._entry.options.get(CONF_LISTS, ()),
                tomorrow=asked.tomorrow,
            )
            if origin:
                self._asked_the_day[origin] = now
            report = day_report(household, today, tomorrow=asked.tomorrow, greeting=asked.greeting)
            return self._speak(user_input, report, ask=anything_else(today.date()))
        if asked and not asked.greeting:
            return self._speak(user_input, DAY_OFF)
        if said := courtesy(user_input.text, self._attr_name):
            if said.goodbye:
                self._forget(self._speaker(user_input))
            return self._speak(user_input, said.text, ask=said.ask)
        return None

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
        people = [state.name for state in self.hass.states.async_all("person")]
        places = [state.name for state in self.hass.states.async_all("zone")]
        words = self._entry.options.get(CONF_PRIVATE_WORDS, ())
        if speaker and (shield := self._talks.shield(speaker)):
            shield.know(people, places, words)
            return shield
        return Shield(people, places, words)

    async def _is_about_the_home(self, user_input: ConversationInput) -> bool:
        """The last check before a model: a home request that wasn't recognised
        the first time, such as one naming a hidden lock."""
        if asks_for_forbidden(user_input.text):
            return True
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
        if ask and self._ticked(LISTEN):
            text, listen = f"{text} {ask}", True
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(text)
        return ConversationResult(
            response=response,
            conversation_id=user_input.conversation_id,
            continue_conversation=listen,
        )
