"""What this home can do for a linked phone, beyond the fridge and the lights: say what there is
to watch, find a photo, show how a download is getting on. Asked for by a linked adult's phone
that's been ticked for it. home_link_door.py has already checked whose message it is.

Each comes from a source. The ones here need no service by name: calendars, sensors and scripts
the owner has picked. A service that has to be spoken to in its own way has a file of its own in
connectors/. Whatever they come from, ability_rules.py decides what may be offered, and what a
phone sends is read there before a source sees it.

Nothing here is given to an AI, spoken in a room, shown on a screen or written in a log by Inglenook:
not a title, a name, or that somebody asked.

Home Assistant itself notes each script it runs, and what it was told, as it does for one that's run
in any other way.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping
from datetime import timedelta
from time import monotonic
from typing import Any, Protocol

from homeassistant.components.calendar import DOMAIN as CALENDAR
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Context, HomeAssistant, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util, slugify

from . import ability_rules as rules
from .ability_rules import Ability, Answer, Asker, Cannot, Need
from .connectors import CONNECTORS
from .const import CONF_SERVICES, CONF_SERVICES_COMING, CONF_SERVICES_DOWNLOADS, CONF_SERVICES_SCRIPTS
from .home_link import PHOTOS, SERVICES, Phone
from .household import ask
from .link_shared import still_ticked
from .link_message import BAD, a_number, refused
from .script_check import why_not

_LOGGER = logging.getLogger(__name__)
ANSWER_WITHIN = 7.5  # seconds. The phone gives up at 8
A_DAY = 86400
_MOST_TEXT = 250_000  # letters in an answer, inside what a message may hold


class Source(Protocol):
    tick: str  # which tick lets a phone have these: SERVICES or PHOTOS

    async def abilities(self) -> list[Ability]: ...

    async def people(self) -> list[dict[str, str]]:
        """Whose viewing it might say something about, for the family to say who each one is."""

    async def run(self, its: Ability, told: Mapping[str, Any], start: int, asker: Asker) -> Answer:
        """Do it, or raise Cannot. `start` is where to carry on in a list."""


class Abilities:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, save_links: Callable[[], Awaitable[None]]) -> None:
        self._hass, self._entry, self._save_links = hass, entry, save_links
        settings = entry.options.get(CONF_SERVICES) or {}
        self._sources: list[Source] = [
            Coming(hass, settings.get(CONF_SERVICES_COMING, ())), Downloads(hass, settings.get(CONF_SERVICES_DOWNLOADS, ())), Scripts(hass, settings.get(CONF_SERVICES_SCRIPTS, ())),
            *(make(hass, entry, picked) for name, make in CONNECTORS.items() if (picked := settings.get(name))),
        ]
        self._doing: dict[tuple[str, str], asyncio.Task[dict[str, Any]]] = {}
        self._undo: dict[tuple[str, str], tuple[str, Callable[[], Awaitable[None]], float]] = {}  # never saved: it can hold somebody's words
        for name, make in CONNECTORS.items():
            if not settings.get(name) and (forget := getattr(make, "forget", None)):
                hass.async_create_task(forget(hass, entry.entry_id), "Forgetting what a service was told to leave alone")
        self._closed = False

    async def async_close(self) -> None:
        """What's being changed is finished, so a phone isn't told it failed when it hadn't."""
        self._closed = True
        if self._doing:
            _, late = await asyncio.wait(self._doing.values(), timeout=5)
            for each in late:
                each.cancel()
            await asyncio.gather(*late, return_exceptions=True)
        self._undo.clear()
        for source in self._sources:
            if close := getattr(source, "async_close", None):
                await close()

    async def only(self, phones: Collection[str]) -> None:
        """The phones that may ask. Another's changes can't be taken back any more."""
        for key in [each for each in self._undo if each[0] not in phones]:
            del self._undo[key]

    # --- a message ----------------------------------------------------------------

    async def answer(self, phone: Phone, its: dict[str, Any], kind: str, body: dict[str, Any]) -> dict[str, Any]:
        if self._closed:
            raise refused("not_linked")
        if "from" in body and not a_number(body["from"], 100_000):
            raise refused(BAD)
        if kind == "abilities":
            sources = self._for(phone)
            offered, people = await asyncio.gather(  # all at once, so it takes as long as the slowest and not all of them together
                asyncio.gather(*map(self._offered, sources)), asyncio.gather(*(_quietly(each.people(), []) for each in sources if not body.get("from")))
            )
            return rules.page([its for some in offered for its, _ in some], body.get("from", 0), [each for some in people for each in some])
        try:
            return await self._do(phone, its, body)
        except Cannot as no:
            return {"result": {"ok": False, "why": no.why}, "show": []}

    def _for(self, phone: Phone) -> list[Source]:
        return [each for each in self._sources if each.tick in phone.may.kinds]

    async def _offered(self, source: Source) -> list[tuple[Ability, Source]]:
        return [(each, source) for each in await _quietly(source.abilities(), []) if rules.may_be_offered(each)]

    async def _find(self, phone: Phone, name: Any) -> tuple[Ability, Source]:
        for source, some in zip(self._sources, await asyncio.gather(*map(self._offered, self._sources)), strict=True):
            for its, there in some:
                if its.id == name:
                    if source.tick not in phone.may.kinds:
                        raise Cannot(rules.NOT_ALLOWED)
                    return its, there
        raise Cannot(rules.NO_SUCH)

    async def _do(self, phone: Phone, its: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        async with asyncio.timeout(ANSWER_WITHIN) as limit:
            try:
                ability, source = await self._find(phone, body.get("id"))
            except TimeoutError as err:
                raise Cannot(rules.NOT_REACHED) from err
        if type(body.get("v")) is not int or body["v"] != ability.v:
            raise Cannot(rules.CHANGED)
        left = max(0.5, (limit.when() or 0) - asyncio.get_running_loop().time())
        if ability.does == rules.READ:
            told = rules.told(ability, body.get("with"))
            try:
                async with asyncio.timeout(left):
                    return _written(await self._run(source.run(ability, told, body.get("from", 0), self._asker(phone, source))))
            except TimeoutError as err:
                raise Cannot(rules.NOT_REACHED) from err
        return await self._change(phone, its, body, ability, source, left)

    # --- a change -------------------------------------------------------------------

    async def _change(self, phone: Phone, its: dict[str, Any], body: dict[str, Any], ability: Ability, source: Source, left: float) -> dict[str, Any]:
        """Once, however often it's asked for. One that takes longer than a phone waits goes on,
        and the phone asks again with the same word."""
        word = body.get("once")
        if not isinstance(word, str) or not 0 < len(word) <= 64 or not word.isprintable():
            raise Cannot(rules.NEEDS)
        if word in its.get("once", ()):
            return {"result": {"ok": True, "again": True}, "show": []}
        if self._closed:
            raise Cannot(rules.DOING)  # nothing was, and the phone asks again with the same word
        this = (phone.id, word)
        if (doing := self._doing.get(this)) is None:
            back = self._taking_back(phone, body, ability) if "undo" in body else None
            told = {} if back else rules.told(ability, body.get("with"))
            doing = self._doing[this] = self._hass.async_create_task(self._really(this, its, ability, source, told, phone, back), "A change a phone asked for", eager_start=False)
            doing.add_done_callback(lambda _: self._doing.pop(this, None))
        try:
            return await asyncio.wait_for(asyncio.shield(doing), left)
        except TimeoutError as err:
            raise Cannot(rules.DOING) from err

    def _taking_back(self, phone: Phone, body: dict[str, Any], ability: Ability) -> tuple[tuple[str, str], Callable[[], Awaitable[None]]]:
        key = (phone.id, body["undo"]) if isinstance(body["undo"], str) else None
        name, back, at = self._undo.get(key, ("", None, 0.0)) if key else ("", None, 0.0)
        if back is None or name != ability.id or monotonic() - at > A_DAY or "with" in body:
            raise Cannot(rules.TOO_LATE)
        return key, back

    async def _really(self, this: tuple[str, str], its: dict[str, Any], ability: Ability, source: Source, told: Mapping[str, Any], phone: Phone, back: Any) -> dict[str, Any]:
        asker = self._asker(phone, source)
        asker.sure()
        if back:
            await self._run(back[1]())
            self._undo.pop(back[0], None)
            answer = Answer()
        else:
            answer = await self._run(source.run(ability, told, 0, asker))
        now = monotonic()
        self._undo = {key: each for key, each in self._undo.items() if now - each[2] <= A_DAY}
        if answer.undo and ability.undo:
            self._undo[this] = (ability.id, answer.undo, now)
        its["once"] = [*its.get("once", ()), this[1]][-40:]
        await self._save_links()
        return {"result": {"ok": True}, **_written(answer)}

    def _asker(self, phone: Phone, source: Source) -> Asker:
        def sure() -> None:
            if not still_ticked(self._entry, phone.id, source.tick):
                raise Cannot(rules.NOT_ALLOWED)

        return Asker(phone.id, sure)

    async def _run(self, doing: Awaitable[Any]) -> Any:
        try:
            return await doing
        except Cannot:
            raise
        except Exception as err:  # noqa: BLE001  each service fails in its own way
            # Only what kind of thing it was. The error itself could have a title or a name in it
            _LOGGER.warning("A service a phone asked home for something from didn't manage it (%s)", type(err).__name__)
            raise Cannot(rules.FAILED) from None


async def _quietly(asking: Awaitable[Any], otherwise: Any) -> Any:
    """One service that's away, or slow, mustn't hide what the others can do."""
    try:
        async with asyncio.timeout(5):
            return await asking
    except Exception:  # noqa: BLE001
        return otherwise


def _written(answer: Answer) -> dict[str, Any]:
    show = rules.fit(answer.show)
    pictures = [item for shape in show for item in _items(shape) if "picture" in item]
    while pictures and len(json.dumps(show, ensure_ascii=False).encode()) > _MOST_TEXT:
        del pictures.pop()["picture"]
    return {"show": show, **({"next": answer.next} if answer.next else {})}


def _items(shape: dict[str, Any]) -> list[dict[str, Any]]:
    return [*shape.get("items", ()), *(shape[key] for key in ("item", "photo") if key in shape), *(each for day in shape.get("days", ()) for each in day["items"])]


# --- the sources that need no service by name ------------------------------------------

class Coming:
    """Programmes and films on their way, from calendars that the owner has picked for it."""

    tick = SERVICES

    def __init__(self, hass: HomeAssistant, calendars: Collection[str]) -> None:
        self._hass, self._calendars = hass, [each for each in calendars if each.startswith(f"{CALENDAR}.")]

    async def people(self) -> list[dict[str, str]]:
        return []

    async def abilities(self) -> list[Ability]:
        if not self._calendars:
            return []
        return [Ability("coming.week", "What's coming up to watch", "Shows the programmes and films due in the next seven days.", rules.COMING, ("what's new to watch this week", "any new episodes", "which films are coming out"))]

    async def run(self, its: Ability, told: Mapping[str, Any], start: int, asker: Asker) -> Answer:
        first = dt_util.start_of_local_day()
        days = [first.date() + timedelta(days=n) for n in range(7)]
        end = dt_util.start_of_local_day(days[-1] + timedelta(days=1))
        found = await asyncio.gather(*(ask(self._hass, CALENDAR, "get_events", each, start_date_time=first.isoformat(), end_date_time=end.isoformat()) for each in self._calendars))
        if all(each is None for each in found):
            raise Cannot(rules.NOT_REACHED)
        items: dict[str, dict[str, Any]] = {str(day): {} for day in days}
        for each in (event for some in found if some for event in some.get("events", ())):
            when = dt_util.parse_datetime(each["start"])
            day = str(dt_util.as_local(when).date()) if when and "T" in each["start"] else each["start"][:10]
            title = str(each.get("summary") or "")
            if day in items and title:
                items[day].setdefault(title.casefold(), {"id": _short(f"{day} {title}"), "title": title, "note": each.get("description")})
        week = [{"day": day, "items": list(some.values())} for day, some in items.items() if some]
        return Answer([{"is": "week", "title": "Coming up", "days": week}] if week else [{"is": "line", "text": "Nothing's due in the next seven days."}])


class Downloads:
    """How they're getting on, from sensors that the owner has picked for it."""

    tick = SERVICES

    def __init__(self, hass: HomeAssistant, sensors: Collection[str]) -> None:
        self._hass, self._sensors = hass, [each for each in sensors if each.startswith("sensor.")]

    async def people(self) -> list[dict[str, str]]:
        return []

    async def abilities(self) -> list[Ability]:
        if not self._sensors:
            return []
        return [Ability("downloads.now", "How downloads are doing", "Shows how downloads are getting on, and how much space is left.", rules.DOWNLOADS, ("is it ready yet", "how are the downloads doing", "is there any space left"))]

    async def run(self, its: Ability, told: Mapping[str, Any], start: int, asker: Asker) -> Answer:
        show: list[dict[str, Any]] = []
        for state in filter(None, map(self._hass.states.get, self._sensors)):
            if state.state in ("unknown", "unavailable") or rules.is_guarded(state.name) or rules.is_guarded(state.entity_id):
                continue
            unit = state.attributes.get("unit_of_measurement")
            try:
                value = round(float(state.state), 1)
            except ValueError:
                show.append({"is": "line", "text": f"{state.name}: {state.state}"})
                continue
            show.append({"is": "progress", "name": state.name, "done": value} if unit == "%" else {"is": "figure", "name": state.name, "value": value, "unit": unit})
        if not show:
            raise Cannot(rules.NOT_REACHED)
        return Answer(show)


class Scripts:
    """A script of the owner's own, which is how anything else gets on the list with no update.
    Its boxes are what it has to be told, and what it hands back is the answer. script_check.py
    reads what it does first, every time, since a script can be changed after it's picked."""

    tick = SERVICES

    def __init__(self, hass: HomeAssistant, scripts: Collection[str]) -> None:
        self._hass, self._scripts = hass, [each for each in scripts if each.startswith("script.")]
        self._choices: dict[str, dict[str, dict[str, Any]]] = {}
        self._called: dict[str, str] = {}  # the script for each id

    async def people(self) -> list[dict[str, str]]:
        return []

    async def abilities(self) -> list[Ability]:
        return [its for each in self._scripts if (its := await self._one(each))]

    def _config(self, entity_id: str) -> Mapping[str, Any] | None:
        there = self._hass.data.get("script")
        config = getattr(there.get_entity(entity_id) if there else None, "raw_config", None)
        return config if isinstance(config, Mapping) else None

    async def why_not(self, entity_id: str) -> str | None:
        """For whoever is picking it."""
        if (config := self._config(entity_id)) is None:
            return "it can't be read"
        if why := await why_not(self._hass, config):
            return why
        its = await self._one(entity_id)
        if its is None:
            return "it has to be told something a phone can't ask for"
        return None if rules.may_be_offered(its) else "its name, description or boxes are too long, or mention a way in, an alarm or a camera"

    async def _one(self, entity_id: str) -> Ability | None:
        state, config = self._hass.states.get(entity_id), self._config(entity_id)
        if state is None or config is None or state.state == "unavailable" or await why_not(self._hass, config):
            return None
        needs, choices = [], {}
        for key, box in (config.get("fields") or {}).items():
            need, back = _need(key, box or {})
            if need is None:
                if (box or {}).get("required"):
                    return None
                continue
            needs.append(need)
            choices[key] = back
        name, only = state.name, [each for each in needs if each.kind == "words"]
        self._choices[entity_id] = choices
        its = f"made.{entity_id.partition('.')[2]}"
        if len(its) > 64:  # cut short, two of them could be the same
            its = f"{its[:47]}.{_short(entity_id)}"
        self._called[its] = entity_id
        return Ability(
            its, name, " ".join(str(config.get("description") or f"Runs \u201c{name}\u201d, which was made at home.").split())[:140], rules.OTHER,
            (name.lower(), *((f"{name.lower()} {{{only[0].id}}}",) if len(only) == 1 else ())), tuple(needs), rules.CHANGE,
            v=int(hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()[:7], 16) + 1,  # changed at all, and somebody has to say yes again
        )

    async def run(self, its: Ability, told: Mapping[str, Any], start: int, asker: Asker) -> Answer:
        entity_id = self._called[its.id]
        name, choices = entity_id.partition(".")[2], self._choices.get(entity_id, {})
        data = {key: str(value) if its_day(value) else choices.get(key, {}).get(value, value) if isinstance(value, str) else value for key, value in told.items()}
        answers = self._hass.services.supports_response("script", name) is not SupportsResponse.NONE
        config, state = self._config(entity_id) or {}, self._hass.states.get(entity_id)
        if config.get("mode", "single") == "single" and state and state.state == "on":
            raise Cannot(rules.DOING)  # Home Assistant would leave this one out and say nothing
        log, quiet = logging.getLogger(f"homeassistant.components.script.{name}"), _Quiet()
        asker.sure()
        log.addFilter(quiet)
        try:
            back = await self._hass.services.async_call("script", name, data, blocking=True, context=Context(), return_response=answers)
        except HomeAssistantError as err:
            raise Cannot(rules.FAILED) from err
        finally:
            log.removeFilter(quiet)
        return Answer(_from_a_script(back) or [{"is": "line", "text": "Done."}])


class _Quiet(logging.Filter):
    """When a script fails, Home Assistant writes down what the service said, and that often has
    in it what was asked for."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            record.msg, record.args, record.exc_info, record.exc_text = "A script that a phone ran didn't finish", (), None, None
        return True


def its_day(value: Any) -> bool:
    return hasattr(value, "isoformat")


def _need(key: str, box: Mapping[str, Any]) -> tuple[Need | None, dict[str, Any]]:
    """A script's box, as something a phone can ask for. A kind it can't is left out."""
    selector = box.get("selector") or {"text": None}
    kind, how = next(iter(selector.items()), ("text", None))
    how = how if isinstance(how, Mapping) else {}
    name, must = " ".join(str(box.get("name") or key.replace("_", " ").capitalize()).split())[:40], bool(box.get("required"))
    if kind == "text" and not how.get("multiple"):
        return Need(key, "words", name, must), {}
    if kind == "date":
        return Need(key, "day", name, must), {}
    if kind == "number" and all(isinstance(how.get(each), int | float) and float(how[each]).is_integer() and how[each] >= 0 for each in ("min", "max")):
        return Need(key, "number", name, must, int(how["min"]), int(how["max"])), {}
    if kind == "select" and how.get("options") and not how.get("multiple"):
        options = [(each["value"], each["label"]) if isinstance(each, Mapping) else (each, each) for each in how["options"]]
        ids = {f"{n}-{slugify(str(value))}"[:64]: value for n, (value, _) in enumerate(options)}
        return Need(key, "choice", name, must, choices=tuple((its, str(label)[:40]) for its, (_, label) in zip(ids, options, strict=True))), ids
    return None, {}


def _from_a_script(back: Any) -> list[dict[str, Any]]:
    """`text`, or `items` with a `title` each. Anything else it hands back isn't passed on."""
    if not isinstance(back, Mapping):
        return []
    show: list[dict[str, Any]] = [{"is": "line", "text": back["text"]}] if isinstance(back.get("text"), str) and back["text"] else []
    if isinstance(items := back.get("items"), list):
        rows = [each if isinstance(each, Mapping) else {"title": each} for each in items[:40]]
        show.append({"is": "list", "items": [{"id": str(n), "title": str(each.get("title") or ""), "note": str(each.get("note") or "")} for n, each in enumerate(rows)]})
    return show


def _short(words: str) -> str:
    return hashlib.sha256(words.encode()).hexdigest()[:16]
