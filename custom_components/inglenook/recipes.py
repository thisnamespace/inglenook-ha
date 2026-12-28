"""A recipe on the family's screen, and turning its steps by voice.

The model is asked to lay a recipe out one way, and plain code reads that. If it can't be
read, the reply is spoken as before. Once a recipe is up, "next step" is answered from it
here, and nothing more is sent.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .planner import shown
from .watch import plain

CLOSED = "I've put the recipe away."

KEEP_SECONDS = 3 * 60 * 60
MOST_LINES = 30

LAYOUT = (
    "You are {name}, a home's assistant. Someone has asked for a recipe, and it will be shown on a "
    "screen in their kitchen. Reply with the recipe only, in exactly this layout, with no other words "
    "and no formatting marks:\n"
    "Title: the dish\n"
    "Serves: a number of people\n"
    "Time: how long it takes in all\n"
    "Ingredients:\n- one on each line, with a metric amount\n"
    "Steps:\n1. one step on each line, in your own words, with times and oven temperatures in Celsius and gas mark\n"
    "Give safe cooking times, and say how to tell that meat, fish or egg is cooked. Use at most 20 "
    "ingredients and 15 short steps. You know nothing about this home or anyone's allergies, so don't "
    "mention them. If it isn't a request for a recipe, answer in one or two plain sentences instead."
)

_ASKS = re.compile(
    r"^(?:(?:please|hey|ok|okay|can you|could you|will you|can i|could i|i want to|i'd like to|let's) )*"
    r"(?:show|find|get|give|look up|see|bring up)(?: me| us)? (?:(?:a|an|the|some|any) )?"
    r"(?:(?:good|nice|easy|quick|simple) )*"
    r"(?:recipes? (?:for|using|with) .+|.+ recipe|how to (?:make|cook|bake|roast) .+|how (?:you|i|we) (?:make|cook|bake|roast) .+)$"
)
_NEXT = re.compile(r"^(?:ok |okay |right |and )?(?:next|next step|the next step|what's next|what's the next step|then what|what now)(?: please)?$")
_STEP = re.compile(r"^(?:go (?:back )?to |read (?:me |out )?|show (?:me )?|what's |what is )?(?:the )?(?:(first) step|step (?:number )?(\d+|one|two|three|four|five|six|seven|eight|nine|ten))(?: please)?$")
_NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_CLOSE = re.compile(r"^(?:close|hide|clear|take down|put away|i'm (?:done|finished) with|we're (?:done|finished) with) (?:the |that |my )?recipe(?: please)?$")
_BACK = re.compile(r"^(?:go )?(?:back|back a step|previous step|the previous step)(?: please)?$")
_AGAIN = re.compile(r"^(?:say (?:that|it) again|repeat(?: that| the step| it)?|again|read (?:that|the step|it)(?: out)?(?: again)?|what was that)(?: please)?$")
_WHAT_IN_IT = re.compile(r"^(?:read (?:me |out )?|what are |tell me )?the ingredients(?: again)?(?: please)?$")
_REOPEN = re.compile(r"^(?:show (?:me |us )?|open |go back to |bring up )(?:the |that |my )?recipe(?: again)?(?: please)?$")


@dataclass(frozen=True)
class Recipe:
    title: str
    serves: str
    time: str
    ingredients: tuple[str, ...]
    steps: tuple[str, ...]
    sites: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "title": self.title, "serves": self.serves, "time": self.time,
            "ingredients": list(self.ingredients), "steps": list(self.steps), "sites": list(self.sites),
        }


@dataclass
class Cooking:
    """The recipe up in one room, and how far along it is."""

    recipe: Recipe
    until: float
    step: int = field(default=0)


def asked_for(text: str) -> bool:
    said = plain(text)
    return bool(_ASKS.match(said)) and not _REOPEN.match(said)


def read(text: str, sites: tuple[str, ...] = ()) -> Recipe | None:
    """The recipe in a reply, or None if it isn't laid out as one."""
    parts: dict[str, list[str]] = {"ingredients": [], "steps": []}
    heads, now = {}, None
    for line in text.splitlines():
        line = re.sub(r"[*_`#]+", "", line).strip()
        if not line:
            continue
        if head := re.match(r"(title|serves|time|ingredients|steps|method)\s*:\s*(.*)$", line, re.IGNORECASE):
            word = head[1].lower().replace("method", "steps")
            now = word if word in parts else None
            if now is None:
                heads[word] = shown(head[2], 80)
        elif now:
            item = shown(re.sub(r"^(?:[-\u2022]|\d+[.)])\s*", "", line), 400)
            if item and len(parts[now]) < MOST_LINES:
                parts[now].append(item)
    if not (heads.get("title") and parts["ingredients"] and parts["steps"]):
        return None
    return Recipe(
        heads["title"], heads.get("serves", ""), heads.get("time", ""),
        tuple(parts["ingredients"]), tuple(parts["steps"]), sites,
    )


def on_screen(recipe: Recipe, child: bool = False) -> str:
    """What to say when one goes up. A room can't check anyone's allergies, so it says so."""
    if child:
        return (
            f"{recipe.title} is on the screen! Ask a grown-up to check what's in it, "
            "and to help with anything hot or sharp."
        )
    parts = [f"{recipe.title} is on the screen."]
    if recipe.time:
        parts.append(f"It takes {recipe.time}.")
    parts.append("I can't check it for allergies, so please look at the ingredients.")
    return " ".join(parts)


def asked_to_close(text: str) -> bool:
    return bool(_CLOSE.match(plain(text)))


def turned(text: str, cooking: Cooking, child: bool = False) -> str | None:
    """Move through the recipe, and what to say. None if this isn't about it."""
    said, steps = plain(text), cooking.recipe.steps
    if _NEXT.match(said):
        if cooking.step + 1 >= len(steps):
            return "That was the last step. Well done!" if child else "That was the last step. Enjoy it."
        cooking.step += 1
    elif _BACK.match(said):
        cooking.step = max(0, cooking.step - 1)
    elif match := _STEP.match(said):
        number = 1 if match[1] else int(match[2]) if match[2].isdigit() else _NUMBERS.index(match[2]) + 1
        if not 1 <= number <= len(steps):
            return f"There are {len(steps)} steps."
        cooking.step = number - 1
    elif _WHAT_IN_IT.match(said):
        return ", ".join(cooking.recipe.ingredients) + "."
    elif _REOPEN.match(said):
        return f"Here is {cooking.recipe.title}."
    elif not _AGAIN.match(said):
        return None
    return f"Step {cooking.step + 1}. {steps[cooking.step]}"
