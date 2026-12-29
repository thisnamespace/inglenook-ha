"""General questions: the daily limit, and what is said when there is no answer.
The model is a stand-in here, so these need no network and no key."""
import asyncio
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace as Block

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
    Reply,
    Search,
    answer,
    read_reply,
    request_for,
    whole_sentences,
)
from custom_components.inglenook.const import DEFAULT_MODEL, MODELS

TODAY = date(2030, 1, 1)
TOMORROW = date(2030, 1, 2)


class FakeBrain:
    def __init__(self, reply="About five metres."):
        self.reply = reply
        self.asked = []

    async def __call__(self, question, earlier, listener):
        self.asked.append(question)
        if isinstance(self.reply, Exception):
            raise self.reply
        return None if self.reply is None else Reply(self.reply)


def ask(brain, budget, today=TODAY, question="how tall is a giraffe"):
    saved = []

    async def save():
        saved.append((budget.day, budget.used))

    reply = asyncio.run(answer(question, brain, budget, today, save))
    return reply.spoken, saved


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


@pytest.mark.parametrize(
    "said, limit, worth_keeping",
    [("Yes.", 5, True), ("", 5, False), (BrainOffline(), 5, False), (BrainRejected(), 5, False), ("Yes.", 0, False)],
)
def test_only_a_real_answer_is_worth_a_follow_up(said, limit, worth_keeping):
    async def save():
        pass

    reply = asyncio.run(answer("q", FakeBrain(said), DailyBudget(limit=limit), TODAY, save))
    assert reply.answered is worth_keeping


def test_it_is_counted_and_saved_before_the_call():
    # Otherwise a restart halfway through would lose the count.
    budget, order = DailyBudget(limit=5), []

    async def save():
        order.append("saved")

    async def brain(question, earlier, listener):
        order.append("called")
        return Reply("Yes.")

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

    assert sorted(reply.spoken for reply in asyncio.run(both())) == sorted(["About five metres.", CAPPED])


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


# --- web search -------------------------------------------------------------

def test_no_search_tool_unless_it_is_switched_on():
    assert "tools" not in request_for("q", search=None)


@pytest.mark.parametrize("model", MODELS)
def test_the_chosen_model_is_the_only_thing_that_changes(model):
    usual, chosen = request_for("q", Search()), request_for("q", Search(), model)
    assert usual["model"] == DEFAULT_MODEL
    assert chosen == {**usual, "model": model}


def test_every_model_has_a_name_in_the_dropdown():
    path = Path(__file__).parents[1] / "custom_components/inglenook/translations/en.json"
    names = json.loads(path.read_text())["selector"]["model"]["options"]
    assert list(names) == list(MODELS)


def test_what_a_search_may_do():
    (tool,) = request_for("q", search=Search(country="GB", blocked=("example.com",)))["tools"]
    assert tool == {
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": 2,
        "user_location": {"type": "approximate", "country": "GB"},
        "blocked_domains": ["example.com"],
    }


def test_no_country_and_nothing_blocked():
    (tool,) = request_for("q", search=Search())["tools"]
    assert "user_location" not in tool and "blocked_domains" not in tool


def _text(text, *urls):
    return Block(type="text", text=text, citations=[Block(url=url) for url in urls] or None)


def _reply(*content, stop_reason="end_turn"):
    reply = read_reply(Block(content=list(content), stop_reason=stop_reason))
    return reply and reply.spoken


FOUND = Block(type="web_search_tool_result", content=[])


def test_only_what_follows_the_search_is_spoken_with_its_source():
    assert _reply(
        _text("I'll look that up."),
        FOUND,
        _text("They won "),
        _text("3-2", "https://www.sport.example/a"),
        _text("."),
    ) == "They won 3-2. That's from sport.example."


def test_two_sources_at_most_and_none_twice():
    reply = _reply(
        FOUND,
        _text("Yes.", "https://a.example/1", "https://a.example/2", "https://b.example", "https://c.example"),
    )
    assert reply == "Yes. That's from a.example and b.example."


def test_a_search_that_never_finished_has_no_answer():
    assert _reply(_text("I'll look that up."), FOUND, stop_reason="pause_turn") is None


def test_formatting_is_not_read_aloud():
    assert _reply(_text("**Flour** and *eggs*.\n- 2 eggs\n# Method")) == "Flour and eggs. 2 eggs Method"


def test_an_answer_that_is_far_too_long_is_cut_and_quick():
    import time

    from custom_components.inglenook import brain

    started = time.perf_counter()
    assert brain.in_plain_words("\n" * 20_000 + "It is tall.") == "It is tall."
    assert time.perf_counter() - started < 0.5
    text = Block(type="text", text="One. " * 5_000, citations=None)
    said = brain.read_reply(Block(stop_reason="end_turn", content=[text]))
    assert len(said.text) <= brain.MOST_LETTERS and said.text.endswith("One.")


@pytest.mark.parametrize("given, said", [
    ("1969. That was the Apollo 11 mission.", "1969. That was the Apollo 11 mission."), ("7. It's a prime.", "7. It's a prime."),
    ("1. Beat it.\n2. Bake it.", "Beat it. Bake it."), ("- One\n- Two", "One Two"),
])
def test_a_number_that_starts_an_answer_is_kept(given, said):
    from custom_components.inglenook.brain import in_plain_words

    assert in_plain_words(given) == said


def test_it_knows_what_day_it_is():
    system = request_for("what's the weather in Brighton", Search("GB"), today=date(2026, 12, 29))["system"]
    assert "Today is Tuesday 29 December 2026." in system


def test_a_search_knows_which_country_a_town_is_in():
    said = request_for("What's the weather in Brighton?", search=Search(country="GB"))["system"]
    assert "code GB" in said
    assert "code" not in request_for("q", search=Search())["system"]
    assert "code GB" not in request_for("q", search=None)["system"]


def test_what_a_page_says_is_put_in_its_own_words():
    assert "own words" in request_for("What's the weather?", search=Search())["system"].split("Search the web")[1]


YR = "https://www.yr.example/london"


def test_a_row_copied_off_a_page_is_not_read_out():
    assert _reply(FOUND, _text("London looks wet, with a high of 9\u00b0C. "), _text("Wednesday 30 Dec. Night: heavy rain \u00b7 Morning: rain \u00b7 Evening: fair", YR)) == (
        "London looks wet, with a high of 9\u00b0C. That's from yr.example."
    )
    assert _reply(FOUND, _text("Lows near 4\u00b0C. "), _text("Maximum minimum temperature:11\u00b0/4\u00b0 Precipitation 12 mm Wind:7 m/s", YR), _text(", so a coat would be sensible.")) == (
        "Lows near 4\u00b0C. So a coat would be sensible. That's from yr.example."
    )
    assert _reply(FOUND, _text("It rains later. Night: rain \u00b7 Morning: rain \u00b7 Evening: fair")) == "It rains later."


def test_a_row_is_kept_when_there_is_nothing_else():
    assert _reply(FOUND, _text("Night: rain \u00b7 Morning: rain \u00b7 Evening: fair", YR)) == "Night: rain, Morning: rain, Evening: fair That's from yr.example."
    assert _reply(FOUND, _text("The result was "), _text("Home: 2 Away: 1", YR), _text(".")) == "The result was Home: 2 Away: 1. That's from yr.example."


def test_an_ordinary_answer_is_left_alone():
    assert _reply(FOUND, _text("Arsenal won. "), _text("The score was 2-1, and it finished at 21:45", YR), _text(".")) == "Arsenal won. The score was 2-1, and it finished at 21:45. That's from yr.example."
