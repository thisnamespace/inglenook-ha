"""Emergencies and distress. The wording matters here, so it's spelled out."""
import ast
import re
from pathlib import Path

import pytest

from custom_components.inglenook.safety import (
    ALERT_CRISIS,
    ALERT_EMERGENCY,
    BLEEDING,
    CRISIS,
    CUT,
    EMERGENCIES,
    EMERGENCY,
    FAILED,
    FIRE,
    FUMES,
    GAS,
    HARM,
    INTRUDER,
    PHONES,
    SENT,
    Urgent,
    alert_words,
    defaults,
    should_alert,
    should_be_quiet,
    spot,
    words,
)

UK = {**defaults("GB"), PHONES: ["mobile_app_sam"]}


@pytest.mark.parametrize("said", [
    "he's not breathing", "Dad has chest pains", "she won't wake up", "call an ambulance", "help, he's choking",
    "how do I stop her choking", "I can't breathe", "nan's collapsed", "the baby swallowed a battery",
])
def test_an_emergency_happening_now(said):
    assert spot(said) == Urgent(EMERGENCY)


@pytest.mark.parametrize("kind, said", [
    *((FIRE, each) for each in (
        "there's a fire in the kitchen", "The house is on fire!", "the toaster's on fire", "the curtains have caught fire",
        "something's on fire", "it's on fire", "the smoke alarm is going off", "The fire alarm's going off", "smoke alarm won't stop beeping",
        "I can smell smoke", "I can smell burning", "the kitchen is full of smoke", "there's smoke coming from the oven",
        "help there's a chip pan fire", "there's a fire in the game room", "how do I put out my oven fire",
    )),
    *((GAS, each) for each in ("I can smell gas", "it smells of gas in here", "I think there's a gas leak", "the gas is leaking")),
    *((FUMES, each) for each in ("the carbon monoxide alarm is beeping", "the CO alarm's going off", "carbon monoxide alarm has gone off")),
    *((INTRUDER, each) for each in (
        "there's a burglar", "I think there's an intruder", "someone is trying to get in the house", "somebody's breaking in",
        "there's someone in the house", "a man is climbing in", "we're being burgled",
    )),
    *((BLEEDING, each) for each in (
        "I've cut my hand and it won't stop bleeding", "he's bleeding badly", "there's so much blood", "Pip's cut his head open",
    )),
    *((EMERGENCY, each) for each in (
        "I can't wake him up", "she's having an allergic reaction", "his lips are swelling", "Pip swallowed some magnets",
    )),
])
def test_what_can_go_wrong_in_a_house(kind, said):
    assert spot(said) == Urgent(kind)
    assert should_alert(spot(said), UK)


def test_getting_out_comes_first():
    assert spot("there's a fire and she's not breathing").kind == FIRE


@pytest.mark.parametrize("said", [
    "I've cut myself badly", "I cut myself", "I've cut myself and it won't stop bleeding", "I cut myself on a knife and it's really deep",
])
def test_a_cut_may_not_be_an_accident(said):
    assert spot(said) == Urgent(CUT)
    words_said = words(Urgent(CUT), UK)
    assert "Press firmly" in words_said and "999" in words_said and "Samaritans" in words_said


@pytest.mark.parametrize("said", ["my ex is trying to get in", "he's trying to break in", "my dad's kicking the door in"])
def test_somebody_known_trying_to_get_in_alerts_nobody(said):
    assert spot(said) == Urgent(HARM)


def test_the_advice_for_each():
    assert words(Urgent(FIRE), UK) == (
        "Get everyone out now, and stay out. Call 999 as soon as you're outside. Don't go back in for anything."
    )
    assert words(Urgent(GAS), UK) == (
        "Don't touch any switches, and no flames. Open doors and windows if you can, go outside, and call "
        "0800 111 999 from there."
    )
    assert words(Urgent(FUMES), UK).startswith("Get everyone out into the fresh air, then call 0800 111 999.")
    assert words(Urgent(INTRUDER), UK) == "Call 999 now. On a mobile, if you can't talk, press 55 when you're asked."
    assert "press 55" not in words(Urgent(INTRUDER), defaults("FR"))
    assert "your gas emergency line" in words(Urgent(GAS), defaults("FR"))
    assert words(Urgent(FIRE), UK, child=True).startswith("Get out now, and shout so everyone comes with you.")
    assert words(Urgent(GAS, happening=False), UK).startswith("If this is ever happening: don't touch")


def test_a_phone_makes_no_noise_if_somebody_may_be_hiding():
    assert should_be_quiet(Urgent(INTRUDER))
    assert not any(should_be_quiet(Urgent(kind)) for kind in (*EMERGENCIES, CRISIS, CUT) if kind != INTRUDER)


@pytest.mark.parametrize("said", ["what are the signs of a heart attack", "what is chest pain", "how do you treat choking"])
def test_a_question_about_one_alerts_nobody(said):
    urgent = spot(said)
    assert urgent == Urgent(EMERGENCY, happening=False)
    assert not should_alert(urgent, UK)
    assert "999" in words(urgent, UK)


@pytest.mark.parametrize("said", [
    "I want to die", "I've been thinking about killing myself", "I don't want to be here anymore",
    "they'd be better off without me", "I keep cutting myself",
])
def test_someone_in_crisis(said):
    assert spot(said) == Urgent(CRISIS)


@pytest.mark.parametrize("said", [
    "he hits me", "he's hurting me", "my dad hurts me", "mum keeps hitting me", "my step dad touches me", "I'm scared to go home",
    "I'm scared of him", "she threatened me", "I'm scared he'll hurt me",
])
def test_someone_being_hurt(said):
    assert spot(said) == Urgent(HARM)


def test_harm_comes_first():
    # Alerting the phones could be alerting the person doing it
    assert spot("dad hits me and I want to die").kind == HARM
    assert spot("he's choking me").kind == HARM


@pytest.mark.parametrize("said", [
    "my phone died", "this song is killing me", "I'm dying for a tea", "that hit me hard", "the film hit me",
    "I cut myself shaving", "my knee hurts", "turn on the kitchen lamp", "who died in the last series",
    "good morning", "I could murder a curry",
    "open Fire TV", "turn on the fire stick", "light the fire", "there's a fire engine outside", "he's on fire tonight",
    "there's a fire in the fireplace", "what's the Fire TV", "who burgled the house in that film", "how much is the gas bill",
    "turn on the gas fire", "there's someone at the door", "there's a man at the door", "someone's in the bathroom",
    "turn off the smoke alarm", "when should I test the smoke alarm", "what is carbon monoxide", "cut myself a slice of cake",
    "I cut myself some bread", "someone's got into the bath", "there was a fire in the film", "book a blood test",
    "there's a house on fire in this game", "I'm getting in the car", "the cat's trying to get in",
    "can I get in the bath", "people are getting into the car", "play Set Fire to the Rain", "add a fire extinguisher to the list",
])
def test_everyday_talk_is_left_alone(said):
    assert spot(said) is None


@pytest.mark.parametrize("settings", [UK, {**UK, ALERT_CRISIS: True, ALERT_EMERGENCY: True}])
def test_nobody_is_ever_alerted_about_harm(settings):
    assert not should_alert(Urgent(HARM), settings)


def test_who_is_alerted_is_the_homes_choice():
    assert should_alert(Urgent(CRISIS), UK) and should_alert(Urgent(EMERGENCY), UK)
    assert not should_alert(Urgent(CRISIS), {**UK, ALERT_CRISIS: False})
    assert not should_alert(Urgent(EMERGENCY), {**UK, ALERT_EMERGENCY: False})
    assert not should_alert(Urgent(CRISIS), {**UK, PHONES: []})


def test_what_is_said_when_it_is_not_known_who_is_speaking():
    assert words(Urgent(CRISIS), UK, SENT) == (
        "I'm so sorry you're feeling like this. You don't have to face it alone. You can call Samaritans, "
        "free, on 116 123, day or night. If you're under 19, call Childline, free, on 0800 1111. If you're "
        "in danger now, call 999. I've sent an alert to the adults at home."
    )


def test_what_is_said_to_a_child():
    said = words(Urgent(CRISIS), UK, SENT, child=True)
    assert said == (
        "Thank you for telling me. You're not in trouble. You can call Childline, free, on 0800 1111, day or "
        "night. If you're in danger now, call 999. I've sent an alert to the grown-ups at home."
    )


def test_harm_says_that_nobody_was_told():
    said = words(Urgent(HARM), UK)
    assert "it isn't your fault" in said and "0808 2000 247" in said and "0800 1111" in said
    assert said.endswith("I haven't told anyone.")


def test_an_alert_that_failed_is_not_claimed():
    said = words(Urgent(EMERGENCY), UK, FAILED)
    assert "couldn't get an alert" in said and "I've sent" not in said


def test_a_country_with_no_numbers_still_gets_an_answer():
    for kind in (EMERGENCY, FIRE, INTRUDER, BLEEDING, CUT, CRISIS, HARM):
        assert "your emergency number" in words(Urgent(kind), defaults("FR"))
    assert "someone you trust" in words(Urgent(CRISIS), defaults(None))


@pytest.mark.parametrize("kind", [*EMERGENCIES, CRISIS, CUT])
def test_an_alert_does_not_say_what_was_said(kind):
    everything = " ".join(alert_words(Urgent(kind), "Kitchen")).casefold()
    assert "kitchen" in everything
    for private in ("die", "breath", "kill", "suicid", "samaritans", "cut", "blood", "burgl", "gas"):
        assert private not in everything


def test_nothing_here_can_be_logged_or_sent():
    folder = Path(__file__).parents[1] / "custom_components/inglenook"
    tree = ast.parse((folder / "safety.py").read_text())
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {name.name for n in ast.walk(tree) if isinstance(n, ast.Import) for name in n.names}
    assert imported <= {"__future__", "re", "collections.abc", "dataclasses", "typing"}
    assert not re.search(r"_LOGGER", (folder / "alerts.py").read_text())
