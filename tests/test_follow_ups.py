"""What goes with a follow-up question, and what doesn't. No Home Assistant here."""
import pytest

from custom_components.inglenook.brain import Reply, request_for
from custom_components.inglenook.controls import DEFAULT_CONTROLS, FOLLOW_UPS
from custom_components.inglenook.follow_ups import MAX_TURNS, FollowUps, Turn
from custom_components.inglenook.shield import Shield

KITCHEN, HALL = "kitchen speaker", "hall speaker"


def shield():
    return Shield(people=["Sam", "Ella"], places=["Brighton"], words=["Larkfield"])


def talk(*questions, answer="Yes."):
    """A talk on the kitchen speaker, as it would have been sent."""
    talks, kept = FollowUps(), shield()
    for question in questions:
        talks.remember(KITCHEN, kept, Turn(kept.hide(question), answer))
    return talks, kept


def earlier(talks, kept, question, speaker=KITCHEN):
    return [turn.question for turn in talks.earlier(speaker, kept.hide(question))]


def test_it_is_off_until_ticked():
    assert FOLLOW_UPS not in DEFAULT_CONTROLS


def test_a_follow_up_takes_the_earlier_questions_with_it():
    talks, kept = talk("find a pancake recipe", "can I freeze them")
    assert earlier(talks, kept, "for how long") == ["find a pancake recipe", "can I freeze them"]


def test_another_speaker_knows_nothing():
    talks, kept = talk("find a pancake recipe")
    assert earlier(talks, kept, "next step", speaker=HALL) == []
    assert talks.shield(HALL) is None


def test_only_the_last_few_go():
    talks, kept = talk(*(f"question {n}" for n in range(MAX_TURNS + 3)))
    kept_questions = earlier(talks, kept, "next step")
    assert len(kept_questions) == MAX_TURNS
    assert kept_questions[-1] == f"question {MAX_TURNS + 2}"


def test_forgetting():
    talks, kept = talk("find a pancake recipe")
    talks.forget(KITCHEN)
    talks.forget(HALL)  # nothing there, and that's fine
    assert earlier(talks, kept, "next step") == []
    assert talks.shield(KITCHEN) is None


# --- privacy ----------------------------------------------------------------

def test_a_name_keeps_its_alias_all_the_way_through():
    talks, kept = talk("what should Sam cook")
    assert kept.hide("and Ella") == "and Person B"
    assert kept.hide("could Sam bake it") == "could Person A bake it"
    assert kept.reveal("Person A or Person B") == "Sam or Ella"


@pytest.mark.parametrize(
    "first, then",
    [
        ("weather in Brighton", "what should Sam wear"),
        ("what should Sam wear", "weather in Brighton"),
        ("weather in Brighton", "what can Sam do in Brighton"),
        ("what can Sam do in Brighton", "weather in Brighton"),
        ("weather in Brighton", "we live in a flat, will it flood"),
    ],
)
def test_a_person_and_a_place_never_go_together(first, then):
    talks, kept = talk(first)
    assert earlier(talks, kept, then) == []


def test_someone_added_during_a_talk_is_hidden_from_then_on():
    _, kept = talk("what should Sam cook")
    kept.know(people=["Sam", "Pip"], places=[], words=[])
    assert kept.hide("would Sam and Pip like it") == "would Person A and Person B like it"


def test_a_place_in_an_answer_counts_too():
    talks, kept = talk("where is good for a day out", answer="Try Brighton.")
    assert earlier(talks, kept, "would Sam like it") == []


def test_a_place_still_goes_as_it_is_after_a_question_about_someone():
    # Or the weather there couldn't be answered for the next five minutes
    _, kept = talk("what should Sam wear")
    assert kept.hide("weather in Brighton") == "weather in Brighton"


def test_what_came_after_the_break_still_goes():
    talks, kept = talk("weather in Brighton", "what should Sam wear", "in what colour")
    assert earlier(talks, kept, "and what shoes") == ["what should Person A wear", "in what colour"]


def test_two_talks_that_overlap_do_not_mix_up_names():
    # Two questions at once on a speaker that had no talk: each has its own aliases
    talks, one, two = FollowUps(), shield(), shield()
    talks.remember(KITCHEN, one, Turn(one.hide("is Sam tall"), "Yes."))
    talks.remember(KITCHEN, two, Turn(two.hide("is Ella tall"), "Yes."))
    assert talks.shield(KITCHEN) is two
    assert len(talks.earlier(KITCHEN, "why")) == 1


# --- what is sent -----------------------------------------------------------

def test_the_request_is_the_talk_in_order():
    request = request_for("for how long", None, earlier=[Turn("can I freeze them", "Yes.")])
    assert request["messages"] == [
        {"role": "user", "content": "can I freeze them"},
        {"role": "assistant", "content": "Yes."},
        {"role": "user", "content": "for how long"},
    ]


def test_sources_are_spoken_but_not_sent_back():
    # Or the model would copy them, and name a source it hadn't used
    reply = Reply("They won 3-2.", ("sport.example",))
    assert reply.spoken == "They won 3-2. That's from sport.example."
    assert "sport" not in reply.text
