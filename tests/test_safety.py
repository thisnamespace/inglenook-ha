"""Emergencies and distress. The wording matters here, so it's spelled out."""
import ast
import re
from pathlib import Path

import pytest

from custom_components.inglenook.safety import (
    ALERT_CRISIS,
    ALERT_EMERGENCY,
    CRISIS,
    EMERGENCY,
    FAILED,
    HARM,
    PHONES,
    SENT,
    Urgent,
    alert_words,
    defaults,
    should_alert,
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
    for kind in (EMERGENCY, CRISIS, HARM):
        assert "your emergency number" in words(Urgent(kind), defaults("FR"))
    assert "someone you trust" in words(Urgent(CRISIS), defaults(None))


@pytest.mark.parametrize("kind", [EMERGENCY, CRISIS])
def test_an_alert_does_not_say_what_was_said(kind):
    everything = " ".join(alert_words(Urgent(kind), "Kitchen")).casefold()
    assert "kitchen" in everything
    for private in ("die", "breath", "kill", "suicid", "samaritans"):
        assert private not in everything


def test_nothing_here_can_be_logged_or_sent():
    folder = Path(__file__).parents[1] / "custom_components/inglenook"
    tree = ast.parse((folder / "safety.py").read_text())
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {name.name for n in ast.walk(tree) if isinstance(n, ast.Import) for name in n.names}
    assert imported <= {"__future__", "re", "collections.abc", "dataclasses", "typing"}
    assert not re.search(r"_LOGGER", (folder / "alerts.py").read_text())
