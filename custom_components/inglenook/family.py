"""The family's own questions: what's for dinner, what's on Thursday, when is swimming.

The answers are in the calendars and lists the home picked, so plain code finds them and
says them. A model couldn't know, and asking one would send what the family is doing. So a
question that's plainly about this family is answered here or not at all.

Like day.py, nothing here may be imported by brain.py or follow_ups.py.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .day import Event, _join, _ordinal, _time, _title, gives_away_an_empty_house, says_the_house_is_empty

MEALS, LIST, DAYS, WHEN, COUNT, WHO, PRIVATE, NO_SUCH_DAY = "meals", "list", "days", "when", "count", "who", "private", "no_such_day"
NOT_A_DAY = "I don't know that date. Which day did you mean?"
LOOK_AHEAD, LOOK_FAR = 60, 366  # days
MOST_EVENTS = 8

_WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_FIXED = {  # said with no year, and the same every year
    "christmas": (12, 25), "christmas day": (12, 25), "christmas eve": (12, 24), "boxing day": (12, 26),
    "new year's eve": (12, 31), "new year": (1, 1), "new year's day": (1, 1), "new years day": (1, 1),
    "valentine's day": (2, 14), "halloween": (10, 31), "bonfire night": (11, 5),
}

_MONTH = "|".join(_MONTHS)
_DATE = rf"(?:the )?(?P<n>\d{{1,2}})(?:st|nd|rd|th)?(?: (?:of )?(?P<month>{_MONTH}))?|(?P<month2>{_MONTH}) (?:the )?(?P<n2>\d{{1,2}})(?:st|nd|rd|th)?"
_SPEC = (
    r"today|tonight|this (?:morning|afternoon|evening)|(?:the )?day after tomorrow|tomorrow(?: (?:morning|afternoon|evening|night))?"
    rf"|(?:this |next )?(?:{'|'.join(_WEEK)})(?: (?:morning|afternoon|evening|night))?|(?:the |this |next )?weekend|(?:the |this |next )?week(?: ahead)?|{_DATE}"
)
_DAY = rf"(?: (?:on|for|at|over|during|in))*(?P<day> (?:{_SPEC}))"
_MAYBE_DAY = rf"(?:{_DAY})?"

_MEAL = r"(?:dinner|tea|lunch|supper|breakfast|dinners|meals)"
_ASKS_MEALS = re.compile(
    rf"(?:(?:what's|what is|what have we got|what do we have|what's planned) for (?:our )?{_MEAL}"
    rf"|what are we (?:having|eating)(?: for (?:our )?{_MEAL})?|what(?:'s| is) cooking"
    rf"|(?:what's|what is|read(?: me)?|tell me|give me)(?: on)? (?:the |our |this week's )?(?:meal ?plan|menu|dinners|meals)){_MAYBE_DAY}"
)
_JOBS = r"(?:chores?|jobs?|to ?dos?)"
_ASKS_CHORES = re.compile(
    rf"(?:what|which|any|are there any|have we got any|do we have any|have i got any) {_JOBS}(?: (?:are|do|have|need|there|we|i|got|left|doing|done|to|be|today|still))*"
    rf"|what(?:'s| is| are) (?:the|my|our|today's) {_JOBS}(?: list)?(?: today)?|what needs doing(?: today)?"
)
_ASKS_SHOPPING = re.compile(
    r"what do we need(?: (?:to (?:buy|get)|from the (?:shops?|supermarket)))*|what(?:'s| is) (?:there )?to buy|what do i need (?:to (?:buy|get) )?from the (?:shops?|supermarket)"
)
_ASKS_LIST = re.compile(
    r"(?:what's|what is|what have we got|what do we have|read(?: me| out)*|tell me what's|check)(?: (?:on|in))? (?:the |my |our )(?P<list>[\w' ]+?)(?: list)?"
)
_ON_A_LIST = re.compile(r"(?:is|are|have we got|do we have|did (?:we|i) put) (?:there )?(?:any )?(?P<item>[\w' ]+?) on (?:the|my|our) (?P<list>[\w' ]+?)(?: list)?")
_SURELY_A_LIST = re.compile(r"\blist$")

_ASKS_DAYS = re.compile(
    r"(?:(?:what's|what is|what have we got|what do we have|what have i got|is there anything|there anything|anything|have we got anything|do we have anything|have we)"
    rf"(?: (?:on|happening|planned|going on|in|the|our|calendar|diary|coming up))*|what are we (?:doing|up to)|are we (?:free|busy|doing anything)|what does){_DAY}(?: look like)?"
    r"|(?:what's|what is|read(?: me)?|(?:is there |there |have we got |do we have )?anything)(?: (?:on|in))? (?:the|our|my) (?:calendar|diary)(?: like)?(?P<diary>)"
)
_ABOUT_WHEN = re.compile(
    rf"(?:when(?:'s| is| are| does| do)|what time(?:'s| is| are| does| do)|what day(?:'s| is| are)) (?P<mine>the |our |my |we have |we've got )?(?:next )?(?P<about>.+?)(?: (?:start|begin|happening|again|next|due))*{_MAYBE_DAY}"
)
_ABOUT_WHETHER = re.compile(
    rf"(?:is it|is there|is|have (?P<we>we) got|do (?P<we2>we) have|has|does|got) (?P<about>.+?){_DAY}"
)
# "Who has swimming today", "who's at football on Thursday", "whose turn is it for bins" isn't one
_WHO_HAS = re.compile(rf"who(?:'s| has| is| have)(?: got| at| doing| going to| on)? (?!the )(?P<about>[\w' ]+?){_MAYBE_DAY}")
_COUNT = re.compile(
    r"how (?:many (?P<unit>days|sleeps|weeks)|long)(?: (?:is it|are there|is there|have we got|left))*(?: (?:until|till|til|to go until|to|before)) (?P<mine>our |my |the )?(?P<about>.+)"
)

_RELATIVES = r"mum|mummy|dad|daddy|nan|nana|nanny|gran|granny|grandma|grandad|grandpa|my (?:husband|wife|partner|son|daughter|sister|brother)|the (?:kids|children|boys|girls)|everyone|everybody|anyone|anybody"
_NEVER_SAID = re.compile(r"\b(?:passwords?|passcode|pin (?:number|code)|door code|alarm code|key ?safe)\b")
_STOP = frozenset(
    "the a an our my we us is are it its it's has have had got get getting go going do does on at in for to of and with next day class lesson"
    " club time start appointment happening again they he she his her their this that any".split()
)


@dataclass(frozen=True)
class Days:
    first: date
    last: date
    label: str  # goes after "nothing in the calendar"

    @property
    def one(self) -> bool:
        return self.first == self.last


@dataclass(frozen=True)
class Asked:
    what: str
    days: Days | None = None
    about: str = ""
    who: str | None = None
    list_name: str | None = None
    item: str | None = None
    sure: bool = True  # False if it could as well be about the wide world
    weeks: bool = False


def plain(text: str) -> str:
    text = text.casefold().replace("\u2019", "'").replace("whats ", "what's ").replace("whens ", "when's ")
    said = " ".join(re.sub(r"[^\w' ]+", " ", text).split())
    said = re.sub(r"^(?:(?:please|hey|ok|okay|so|and|um|er|can you (?:please )?tell me|could you tell me|can you tell us|do you know|remind me) )+", "", said)
    return re.sub(r" (?:please|then|thanks|thank you)$", "", said)


def days_in(text: str, today: date) -> Days | None:
    """The days meant by "Thursday", "this weekend" or "the 5th"."""
    said = re.sub(r"^(?:on|for|at|over|during|in) ", "", text.strip())
    said = re.sub(r"(?<=\w) (?:morning|afternoon|evening|night)$", "", said) if not said.startswith("this ") else said
    if said in ("today", "tonight", "this morning", "this afternoon", "this evening"):
        return Days(today, today, "tonight" if said in ("tonight", "this evening") else "today")
    if said == "tomorrow":
        return Days(today + timedelta(1), today + timedelta(1), "tomorrow")
    if said.endswith("day after tomorrow"):
        return _one(today + timedelta(2))
    following, bare = said.startswith("next "), re.sub(r"^(?:the|this|next) ", "", said)
    if bare in _WEEK:
        ahead = (_WEEK.index(bare) - today.weekday()) % 7
        return _one(today + timedelta(ahead or 7 * following)) if ahead or following else Days(today, today, "today")
    if bare == "weekend":
        saturday = today + timedelta((5 - today.weekday()) % 7)
        if today.weekday() == 6 and not following:
            return Days(today, today, "today")
        saturday += timedelta(7 * following)
        return Days(saturday, saturday + timedelta(1), "next weekend" if following else "this weekend")
    if bare in ("week", "week ahead"):
        if following:
            monday = today + timedelta(7 - today.weekday())
            return Days(monday, monday + timedelta(6), "next week")
        if said.startswith("this "):
            return Days(today, today + timedelta(6 - today.weekday()), "this week")
        return Days(today, today + timedelta(6), "in the next seven days")
    if match := re.fullmatch(_DATE, said):
        number, month = int(match["n"] or match["n2"]), match["month"] or match["month2"]
        return _on_the(number, _MONTHS.index(month) + 1 if month else None, today)
    return None


def _on_the(number: int, month: int | None, today: date) -> Days | None:
    """The next time that date comes round."""
    for ahead in range(LOOK_FAR + 1):
        day = today + timedelta(ahead)
        if day.day == number and month in (None, day.month):
            return _one(day)
    return None


def _one(day: date) -> Days:
    return Days(day, day, f"on {day:%A} the {_ordinal(day.day)}")


class _NoSuchDay(Exception):
    """The 31st of June."""


def asked(
    text: str, today: date, *, names: Collection[str] = (), lists: Collection[str] = (), just_asked: bool = False
) -> Asked | None:
    """What a question about this family wants, or None if it isn't one."""
    try:
        return _asked(text, today, names=names, lists=lists, just_asked=just_asked)
    except _NoSuchDay:
        return Asked(NO_SUCH_DAY)


def _asked(
    text: str, today: date, *, names: Collection[str] = (), lists: Collection[str] = (), just_asked: bool = False
) -> Asked | None:
    said, people = plain(text), {name.casefold() for name in names}
    who = "|".join(sorted(map(re.escape, people), key=len, reverse=True)) or r"(?!)"
    if _private(said, who):
        return Asked(PRIVATE)

    def days(match: re.Match[str], otherwise: Days | None = None) -> Days | None:
        if not match["day"]:
            return otherwise
        if (found := days_in(match["day"], today)) is None:
            raise _NoSuchDay
        return found

    if just_asked and (match := re.fullmatch(rf"(?:(?:what|how) about )?{_SPEC}", re.sub(r"^(?:(?:what|how) about )?(?:on )?", "", said))):
        if spec := days_in(match.group(), today):
            return Asked(DAYS, spec)
    if match := _ASKS_MEALS.fullmatch(said):
        week = Days(today, today + timedelta(6), "in the next seven days") if re.search(r"plan|menu|meals|dinners", said) else Days(today, today, "today")
        return Asked(MEALS, days(match, week))
    if _ASKS_CHORES.fullmatch(said):
        return Asked(LIST, list_name="chores")
    if _ASKS_SHOPPING.fullmatch(said):
        return Asked(LIST, list_name="shopping")
    known = {_list_words(name) for name in lists}
    if (match := _ASKS_LIST.fullmatch(said)) and (_list_words(match["list"]) in known or _SURELY_A_LIST.search(said)):
        return Asked(LIST, list_name=match["list"])
    if match := _ASKS_DAYS.fullmatch(said):
        return Asked(DAYS, days(match, Days(today, today + timedelta(6), "in the next seven days")))
    # Only a list the home has, or "is football on the TV" would be about a TV list
    if (match := _ON_A_LIST.fullmatch(said)) and (
        _list_words(match["list"]) in known | {"shopping", "chores"} or _SURELY_A_LIST.search(said)
    ):
        return Asked(LIST, list_name=match["list"], item=match["item"])
    if match := _WHO_HAS.fullmatch(said):
        return Asked(WHO, days(match, Days(today, today + timedelta(6), "in the next seven days")), match["about"], sure=False)
    # Theirs: "what has Ella got on Thursday", "what's Pip doing tomorrow", "what's Mum's calendar like"
    if match := re.fullmatch(
        rf"(?:what(?:'s| is| has| does|'re| are)?|has|does|is) (?P<who>{who})(?:'s (?:calendar|diary|day|week))?"
        rf"(?: (?:got|have|doing|up to|on|anything|planned|busy|free|like|look))*{_MAYBE_DAY}", said
    ):
        return Asked(DAYS, days(match, Days(today, today, "today")), who=match["who"])
    if match := re.fullmatch(rf"what(?:'s| is) (?:on|in) (?P<who>{who})'s (?:calendar|diary){_MAYBE_DAY}", said):
        return Asked(DAYS, days(match, Days(today, today, "today")), who=match["who"])
    if match := _COUNT.fullmatch(said):
        return _about(match, who, Asked(COUNT, weeks=match["unit"] == "weeks"))
    if match := _ABOUT_WHEN.fullmatch(said):
        return _about(match, who, Asked(WHEN, days(match)))
    if match := _ABOUT_WHETHER.fullmatch(said):
        return _about(match, who, Asked(WHEN, days(match)))
    return None


def _about(match: re.Match[str], who: str, found: Asked) -> Asked | None:
    """Ella's swimming is ours. The Olympics might not be."""
    about = match["about"]
    person = re.search(rf"\b(?P<who>{who})(?:'s)?\b", about)
    groups = match.groupdict()
    ours = (groups.get("mine") or "").strip() in ("our", "my", "we have", "we've got") or groups.get("we") or groups.get("we2")
    sure = bool(person or ours or re.search(r"\b(?:bins?|recycling)\b", about))
    about = about.replace(person.group(), " ").strip() if person else about
    return Asked(
        found.what, found.days, " ".join(about.split()), person["who"] if person else None, sure=sure, weeks=found.weeks
    )


def _private(said: str, who: str) -> bool:
    someone = rf"(?:{who}|{_RELATIVES})"
    return bool(
        _NEVER_SAID.search(said)
        or re.search(rf"^where(?:'s| is| are| was| did| has| have) {someone}(?: (?:now|gone|been|going|go|today|at|right now))*$", said)
        or re.search(rf"^(?:is|are) {someone} (?:home|in|out|back|here|away|awake|asleep|at \w+|on holiday)\b", said)
        or re.search(rf"^(?:what|who|when) (?:did|has|have) {someone} (?:say|said|ask|asked|tell|told|look|looked|talk|do|done|been)\b", said)
        or re.search(rf"\b(?:are|is|will|when are|when will) (?:we|{someone}|the \w+) (?:be )?(?:away|on (?:our |their )?holidays?|abroad|out|leaving|flying|going away)\b", said)
        or re.search(r"^(?:when|what time)(?:'s| is| are| do) (?:our|my|we) .*\b(?:holidays?|flights?|trip|away|fly|leave)\b", said)
    )


def _list_words(name: str) -> str:
    return re.sub(r"(?: list|^the )", "", " ".join(re.sub(r"[^\w' ]+", " ", name.casefold()).split())).strip()


def means_shopping(name: str) -> bool:
    return _list_words(name) == "shopping"


# --- the answers -------------------------------------------------------------


def which_list(wanted: str, lists: Mapping[str, list[str] | None], groups: Mapping[str, Collection[str]]) -> list[str]:
    """The lists they mean. `groups` are the ones the home said hold chores or shopping."""
    words = _list_words(wanted)
    named = [name for name in lists if _list_words(name) == words]
    if named:
        return named
    kind = "chores" if re.fullmatch(_JOBS, words) else "shopping" if re.fullmatch(r"shopping|shop|groceries|grocery|food", words) else None
    if kind is None:
        return []
    if groups.get(kind):
        return [name for name in lists if name in groups[kind]]
    like = r"chore|job|to ?do|task" if kind == "chores" else r"shop|grocer|food"
    return [name for name in lists if re.search(like, name.casefold())]


def say_list(question: Asked, lists: Mapping[str, list[str] | None], groups: Mapping[str, Collection[str]]) -> str:
    names = which_list(question.list_name or "", lists, groups)
    if not names:
        return f"I can't see a {_title(_list_words(question.list_name or ''))} list. One can be picked in my settings."
    if any(lists[name] is None for name in names):
        return f"I couldn't check {_title(names[0])}."
    found = [_title(i) for name in names for i in lists[name] or [] if _title(i) and not says_the_house_is_empty(i)]
    if question.item:
        wanted = _stems(question.item)
        has = next((each for each in found if wanted and wanted <= _stems(each)), None)
        return f"Yes, {has} is on there." if has else f"No, I can't see {question.item} on there."
    if not found:
        return f"There's nothing on {_title(names[0])}."
    return f"{_title(names[0]) if len(names) == 1 else 'There are'}: {_join(found, 12)}."


def say_meals(question: Asked, meals: Sequence[Event] | None) -> str:
    days = question.days
    if meals is None:
        return "I couldn't check the meal plan."
    by_day = _by_day([m for m in meals if _title(m.title) and not says_the_house_is_empty(m.title)], days)
    if not by_day:
        return f"There's no meal planned {days.label}."
    if days.one:
        ((_, found),) = by_day.items()
        return f"{_opening(days)} it's {_join([_title(m.title) for m in found], 4)}."
    return " ".join(f"{day:%A}: {_join([_title(m.title) for m in found], 4)}." for day, found in by_day.items())


def tonight(meals: Sequence[Event]) -> str | None:
    """Dinner, for somebody who has just walked in."""
    kept = [title for m in meals if (title := _title(m.title)) and not says_the_house_is_empty(m.title)]
    return f"It's {_join(kept, 2)} tonight." if kept else None


def say_days(question: Asked, events: Sequence[tuple[str, Event]] | None) -> str:
    """`events` come with the name of their calendar."""
    days = question.days
    if events is None:
        return "I couldn't check the calendar."
    wanted = _theirs(events, question.who)
    kept = _once([e for _, e in wanted if not gives_away_an_empty_house(e)])
    by_day = _by_day(kept, days)
    whose = f" for {question.who.title()}" if question.who else ""
    if not by_day:
        left_out = _by_day([e for _, e in wanted], days)
        return f"I have nothing{whose} {days.label}." if left_out else f"There's nothing in the calendar{whose} {days.label}."
    if days.one:
        ((_, found),) = by_day.items()
        return f"{_opening(days)}{whose}: {_join([_spoken(e) for e in found], MOST_EVENTS)}."
    said, spare = [], MOST_EVENTS
    for day, found in by_day.items():
        if spare <= 0:
            break
        said.append(f"{day:%A}: {_join([_spoken(e) for e in found], spare)}.")
        spare -= len(found)
    more = sum(map(len, by_day.values())) - MOST_EVENTS
    if more > 0 and spare <= 0 and len(said) < len(by_day):
        said.append("There's more after that.")
    return " ".join(said)


def say_who(question: Asked, events: Sequence[tuple[str, Event]] | None, names: Collection[str] = ()) -> str | None:
    """Whose calendar it's in. None if nothing like it is there, since it may not be about
    this family at all."""
    if events is None:
        return None
    wanted, whose = _stems(question.about), {}
    for calendar, event in events:
        if wanted and wanted <= _stems(event.title) and question.days.first <= _day(event) <= question.days.last:
            if not gives_away_an_empty_house(event):
                whose.setdefault((_day(event), str(event.start), _title(event.title)), (event, []))[1].append(_title(calendar))
    if not whose:
        return None
    said = []
    for (day, _, _), (event, calendars) in sorted(whose.items())[:4]:
        when = "" if question.days.one else f" on {day:%A}"
        said.append(f"{_spoken(event)}{when}, {_on_calendars(calendars, names)}")
    return f"{_opening(question.days) + ': ' if question.days.one else ''}{'; '.join(said)}."


def _on_calendars(calendars: Sequence[str], names: Collection[str]) -> str:
    people = {name.casefold() for name in names}
    each = [f"{c}'s" if c.casefold() in people else f"the {re.sub(' calendar$', '', c, flags=re.IGNORECASE)}" for c in calendars]
    return f"on {_join(each, 3)} calendar{'s' if len(each) > 1 else ''}"


GIVES_AWAY = object()  # it was found, and a room can't be told


def say_when(question: Asked, events: Sequence[tuple[str, Event]] | None, now: datetime) -> str | object | None:
    """None if it isn't in the calendar and it may not be about this family at all."""
    if events is None:
        return "I couldn't check the calendar." if question.sure else None
    wanted = _stems(question.about)
    if not wanted and not question.who:
        return None
    found = [
        e for _, e in _theirs(events, question.who)
        if wanted <= _stems(e.title) and (e.all_day or e.end > now)
        and (question.days is None or question.days.first <= _day(e) <= question.days.last)
    ]
    named = f"{question.who.title()}'s {question.about}" if question.who and question.about else question.about or f"anything for {(question.who or '').title()}"
    if not found:
        if not question.sure:
            return None
        return f"I can't see {named} in the calendar{f' {question.days.label}' if question.days else ''}."
    soonest = min(found, key=lambda e: (_day(e), not e.all_day, str(e.start)))
    if gives_away_an_empty_house(soonest):
        return GIVES_AWAY
    day, today = _day(soonest), now.date()
    if question.what == COUNT:
        return f"{_until(day, today, question.weeks)} {_title(soonest.title)}."
    when = {0: "today", 1: "tomorrow"}.get((day - today).days, f"on {day:%A} the {_ordinal(day.day)}{f' of {day:%B}' if day.month != today.month else ''}")
    return f"{_title(soonest.title)} is {when}{'' if soonest.all_day else f', at {_time(soonest.start)}'}."


def fixed_day(about: str, today: date) -> date | None:
    """Christmas, or the 5th of March."""
    about = re.sub(r"^the ", "", about)
    if about in _FIXED:
        month, number = _FIXED[about]
    elif match := re.fullmatch(_DATE, about):
        month, number = match["month"] or match["month2"], int(match["n"] or match["n2"])
        month = _MONTHS.index(month) + 1 if month else None
    else:
        return None
    found = _on_the(number, month, today)
    return found.first if found else None


def say_count(day: date, today: date, about: str, weeks: bool) -> str:
    name = about.title().replace("'S", "'s") if about in _FIXED else f"{day:%A} the {_ordinal(day.day)} of {day:%B}"
    return f"{_until(day, today, weeks)} {name}."


def say_which_day(day: date, today: date, about: str) -> str:
    """"What day is Christmas" wants the day, not a count."""
    name = about.title().replace("'S", "'s") if about in _FIXED else f"{day:%B} the {_ordinal(day.day)}"
    return f"{name} is today." if day == today else f"{name} is on a {day:%A} this time." if about not in _FIXED else f"{name} is on {day:%A} the {_ordinal(day.day)} of {day:%B}."


def _until(day: date, today: date, weeks: bool) -> str:
    ahead = (day - today).days
    if ahead == 0:
        return "It's today:"
    if weeks and ahead >= 14:
        spare = ahead % 7
        return f"It's {ahead // 7} weeks{f' and {spare} day' + ('s' if spare != 1 else '') if spare else ''} until"
    return f"It's {ahead} day{'s' if ahead != 1 else ''} until"


def _opening(days: Days) -> str:
    return days.label[0].upper() + days.label[1:]


def _spoken(event: Event) -> str:
    return _title(event.title) + (" all day" if event.all_day else f" at {_time(event.start)}")


def _day(event: Event) -> date:
    return event.start.date() if isinstance(event.start, datetime) else event.start


def _by_day(events: Sequence[Event], days: Days) -> dict[date, list[Event]]:
    """By the day each starts. One left over from last night belongs to last night."""
    found: dict[date, list[Event]] = {}
    for event in sorted(events, key=lambda e: (_day(e), not e.all_day, str(e.start))):
        if days.first <= _day(event) <= days.last:
            found.setdefault(_day(event), []).append(event)
    return found


def _once(events: Sequence[Event]) -> list[Event]:
    """One each, if it's in two calendars."""
    return list({(_title(e.title).casefold(), str(e.start)): e for e in events if _title(e.title)}.values())


def _theirs(events: Sequence[tuple[str, Event]], who: str | None) -> list[tuple[str, Event]]:
    """In their calendar, or with their name in it."""
    if not who:
        return list(events)
    name = re.compile(rf"\b{re.escape(who)}(?:'s)?\b", re.IGNORECASE)
    return [(calendar, e) for calendar, e in events if name.search(calendar) or name.search(e.title)]


def _stems(text: str) -> frozenset[str]:
    """"Bins" and "bin day" are about the same thing."""
    words = re.sub(r"'s\b", "", " ".join(re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).split())).split()
    return frozenset(re.sub(r"(?<=\w{3})(?:s|es)$", "", word) for word in words if word not in _STOP)
