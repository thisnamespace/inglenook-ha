"""General questions: one small model, on the family's own key.

It gets the question as spoken and nothing else: no device, no room, no name, no
earlier questions, and no tools. So whatever it is asked, it can only answer.

The call to Anthropic is passed in, which keeps the limit and the replies
testable with no network, no key and no Home Assistant.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from .const import MAX_TOKENS, MODEL_SMALL, TIMEOUT_SECONDS

OFF = "Looking things up is switched off"
CAPPED = "That's all the questions I can look up today. Lights and timers still work"
OFFLINE = "I can't get online to answer that. Lights and timers still work"
NOT_WORKING = "I can't look that up. Something needs fixing in Inglenook's settings"
NO_ANSWER = "I can't help with that one"

SYSTEM_PROMPT = (
    "You answer general questions asked aloud at home. Your reply is read out by "
    "a speaker, so use one to three short plain sentences, with no lists, symbols, "
    "links or formatting. Answer in the language of the question. Children may be "
    "listening. You can't control anything, look anything up, or see anything about "
    "this home or the people in it. If a question needs that, or needs news or "
    "anything recent, say you can't tell from here. Never say you have done "
    "something."
)

Brain = Callable[[str], Awaitable[str | None]]


class BrainOffline(Exception):
    """The provider couldn't be reached in time, or is having trouble."""


class BrainRejected(Exception):
    """The provider said no: a bad key, no credit, or a request it won't take."""


@dataclass
class DailyBudget:
    """How many questions may go to the model in a day. Nought means none."""

    limit: int
    day: date | None = None
    used: int = 0

    def take(self, today: date) -> bool:
        """Use one of today's questions, if there is one left."""
        if self.day != today:
            self.day, self.used = today, 0
        if self.used >= self.limit:
            return False
        self.used += 1
        return True


async def answer(
    question: str,
    brain: Brain,
    budget: DailyBudget,
    today: date,
    save: Callable[[], Awaitable[None]],
) -> str:
    """What to say to a general question. The question is counted, and the count
    saved, before the call, so failures and restarts can't be used to get past
    the limit."""
    if budget.limit <= 0:
        return OFF
    if not budget.take(today):
        return CAPPED
    await save()
    try:
        reply = await brain(question)
    except BrainOffline:
        return OFFLINE
    except BrainRejected:
        return NOT_WORKING
    return (reply or "").strip() or NO_ANSWER


def whole_sentences(text: str) -> str:
    """Drop a last sentence that was cut off, unless it is the only one."""
    match = re.match(r"(.*[.!?])(?:\s|$)", text, re.DOTALL)
    return match.group(1) if match else text


def anthropic_brain(client: Any) -> Brain:
    """The real call. No retries, so one question is one call at most."""

    async def ask(question: str) -> str | None:
        import anthropic  # here, so the fast tests don't need it installed

        try:
            message = await client.with_options(
                max_retries=0, timeout=TIMEOUT_SECONDS
            ).messages.create(
                model=MODEL_SMALL,
                max_tokens=MAX_TOKENS,
                system=SYSTEM_PROMPT,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": question}],
            )
        except anthropic.APIConnectionError as err:  # timeouts included
            raise BrainOffline from err
        except anthropic.APIStatusError as err:
            # Too busy or broken at their end, or a no to this key or request
            busy = err.status_code == 429 or err.status_code >= 500
            raise (BrainOffline if busy else BrainRejected) from err
        except anthropic.APIError as err:
            raise BrainRejected from err

        if message.stop_reason == "refusal":
            return None
        text = " ".join(
            block.text.strip() for block in message.content if block.type == "text"
        )
        return whole_sentences(text) if message.stop_reason == "max_tokens" else text

    return ask
