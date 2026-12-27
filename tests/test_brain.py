"""General questions: the daily limit, and what is said when there is no answer.
The model is a stand-in here, so these need no network and no key."""
import asyncio
from datetime import date

import pytest

from custom_components.inglenook.brain import (
    CAPPED,
    NO_ANSWER,
    NOT_WORKING,
    OFF,
    OFFLINE,
    BrainOffline,
    BrainRejected,
    DailyBudget,
    answer,
    whole_sentences,
)

TODAY = date(2030, 1, 1)
TOMORROW = date(2030, 1, 2)


class FakeBrain:
    def __init__(self, reply="About five metres."):
        self.reply = reply
        self.asked = []

    async def __call__(self, question):
        self.asked.append(question)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def ask(brain, budget, today=TODAY, question="how tall is a giraffe"):
    saved = []

    async def save():
        saved.append((budget.day, budget.used))

    reply = asyncio.run(answer(question, brain, budget, today, save))
    return reply, saved


def test_a_question_is_answered_and_counted():
    brain, budget = FakeBrain(), DailyBudget(limit=2)
    assert ask(brain, budget) == ("About five metres.", [(TODAY, 1)])
    assert brain.asked == ["how tall is a giraffe"]


def test_the_limit_stops_the_model_being_called():
    brain, budget = FakeBrain(), DailyBudget(limit=2)
    replies = [ask(brain, budget)[0] for _ in range(4)]
    assert replies[2:] == [CAPPED, CAPPED]
    assert len(brain.asked) == 2


def test_the_count_starts_again_the_next_day():
    brain, budget = FakeBrain(), DailyBudget(limit=1)
    ask(brain, budget)
    assert ask(brain, budget)[0] == CAPPED
    assert ask(brain, budget, today=TOMORROW)[0] == "About five metres."


def test_a_limit_of_nought_turns_it_off():
    brain = FakeBrain()
    assert ask(brain, DailyBudget(limit=0))[0] == OFF
    assert brain.asked == []


@pytest.mark.parametrize(
    "error, words", [(BrainOffline(), OFFLINE), (BrainRejected(), NOT_WORKING)]
)
def test_a_failure_is_said_plainly_and_still_counts(error, words):
    # A call that failed may still have been charged, so it counts.
    budget = DailyBudget(limit=5)
    assert ask(FakeBrain(error), budget)[0] == words
    assert budget.used == 1


@pytest.mark.parametrize("empty", ["", "   ", None])
def test_an_empty_reply_is_not_spoken_as_silence(empty):
    assert ask(FakeBrain(empty), DailyBudget(limit=5))[0] == NO_ANSWER


def test_it_is_counted_and_saved_before_the_call():
    # Otherwise a restart halfway through would lose the count.
    budget, order = DailyBudget(limit=5), []

    async def save():
        order.append("saved")

    async def brain(question):
        order.append("called")
        return "Yes."

    asyncio.run(answer("q", brain, budget, TODAY, save))
    assert order == ["saved", "called"]


def test_two_questions_at_once_cannot_both_take_the_last_one():
    brain, budget = FakeBrain(), DailyBudget(limit=1)

    async def save():
        await asyncio.sleep(0)

    async def both():
        return await asyncio.gather(
            *(answer("q", brain, budget, TODAY, save) for _ in range(2))
        )

    assert sorted(asyncio.run(both())) == sorted(["About five metres.", CAPPED])


@pytest.mark.parametrize(
    "cut, spoken",
    [
        ("It is tall. It eats leaves. It sle", "It is tall. It eats leaves."),
        ("Pi is 3.14 and it goes", "Pi is 3.14 and it goes"),
        ("Done.", "Done."),
    ],
)
def test_a_reply_cut_short_ends_on_a_whole_sentence(cut, spoken):
    assert whole_sentences(cut) == spoken
