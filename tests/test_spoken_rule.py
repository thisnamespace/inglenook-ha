"""What's asked aloud, and whether a grown-up's phone may read it. Written from the side of
somebody who is afraid of whoever has that phone."""
import pytest

from custom_components.inglenook import manner, permission, spoken_rule as spoken

EGG = {"room": "kitchen", "rooms": ["kitchen"], "children": ["ella"], "child": False, "unsure": False, "hushed": False}

# Each was kept, and sent to every grown-up's phone, before a reviewer tried them
KEPT_ONCE = """what is women's aid|what does women's aid do|what is clare's law|what is an occupation order|what does consent mean|what is the age of consent|how do you cover up a black eye|how does someone get out of a marriage
how do you leave a relationship|what are the signs of a bad relationship|what is a toxic relationship|how do people move out quickly|where is the nearest women's centre|what time is the last train to leeds|how do you block someone's number
how do you find an air tag in a car|can someone read your texts|how do you stop someone finding you|is it normal to be shouted at every day|what is stealthing|what is marital rape|what is walking on eggshells|what does the silent treatment mean
what is a safe word|how do you know if someone is lying|what is a panic attack|what is post natal psychosis|what does stealing from a partner count as|how do you change the locks|what is a trauma bond|how do you turn off location sharing
how do you tell if a phone is being listened to|who can help if someone is scared|what is al anon|what are the symptoms of chlamydia|how do you get a passport for a child without the father|what is a forced marriage|what is honour based violence
what is grooming|how do foodbanks work|how do you open a bank account in secret|what is a miscarriage|how late can a period be|what is the morning after pill|what does bisexual mean|am i gay|what does transgender mean|how do you come out to your parents""".replace("\n", "|").split("|")


def _kept(question="how long do you boil an egg", answer="About seven minutes.", kind=None, **more):
    kind = permission.kind_of(question) if kind is None else kind
    return spoken.may_be_kept(question, answer, kind, **{**EGG, **more})


@pytest.mark.parametrize("question", [
    "how long do you boil an egg", "what's a good recipe for pancakes", "how do you roast a chicken", "who won the football", "what was the cricket score", "when is the grand prix", "will it rain tomorrow", "what's the weather like this afternoon",
    "what time is sunset", "what's on tv tonight", "how do you spell necessary", "tell me a joke",
])
def test_what_is_surely_harmless_is_kept(question):
    assert _kept(question), permission.kind_of(question)


@pytest.mark.parametrize("question", ["whats the weather tomorrow", "whats a good recipe for pancakes", "whats on tv tonight", "whens the grand prix", "hows the weather today", "whos playing the football"])
def test_and_so_is_the_same_thing_with_no_apostrophe(question):
    """Speech recognition often leaves it out."""
    assert _kept(question), permission.kind_of(question)


@pytest.mark.parametrize("question", [q for q in (each.replace("what is", "whats").replace("who can", "whos can").replace("'", "") for each in KEPT_ONCE)] + ["whats the capital of france", "whats the weather in leeds tomorrow", "whos queen mary", "whats a recipe for him"])
def test_and_that_lets_nothing_new_in(question):
    assert not _kept(question)


@pytest.mark.parametrize("question", ["whats womens aid", "whats clares law", "whats an occupation order", "whats a panic attack", "whos can help if someone is scared"])
def test_and_the_worrying_ones_still_start_the_quiet_hour(question):
    assert spoken.is_worrying(question)


@pytest.mark.parametrize("question", KEPT_ONCE)
def test_what_was_kept_and_should_not_have_been(question):
    assert not _kept(question)
    assert spoken.is_worrying(question)  # and it starts the quiet hour
    assert not _kept("how long do you boil an egg", question)  # nor when only the answer says it


@pytest.mark.parametrize("question", [
    "how tall is a giraffe", "what is the capital of france", "who was queen mary", "how far is the moon", "where is the station", "what time do the shops shut", "what does solicitor mean", "how much is a train ticket",
    "what's the weather in leeds tomorrow", "will it rain in cornwall on friday", "who wrote why does he do that", "what's on at the women's centre tonight", "how do you get a match on a dating app", "is boxing day a bank holiday",
    "how long do you boil an egg and where can somebody stay tonight", "how do you spell the name of the refuge", "how do you cook when you've got no money for food and nobody to ask about it at all any more",
])
def test_and_anything_it_is_not_sure_of_is_not(question):
    """It starts from a short list, so these need no word of their own to be left out."""
    assert not _kept(question)


@pytest.mark.parametrize("question", ["is he at the football", "did they win the cricket", "how do you cook for somebody who's left", "what's a recipe for one person"])
def test_nor_is_anything_about_somebody(question):
    assert not _kept(question)


def test_a_recipe_may_beat_an_egg_and_leave_it_to_cool():
    assert _kept("what's a good recipe for pancakes", "Beat the eggs, leave to stand, and fry.")
    assert not _kept("what's a good recipe for pancakes", "Beat the eggs. If he hits you, call the police.")


def test_a_sum_worked_out_here_is_kept():
    assert _kept("6 ounces in grams", "That's about 170 grams.", spoken.SUM)
    assert not _kept("6 ounces in grams", "That's about 170 grams.", "facts")


@pytest.mark.parametrize("change", [
    {"room": None}, {"room": "lounge"}, {"rooms": []}, {"room": "ella", "rooms": ["ella"]}, {"child": True}, {"unsure": True}, {"hushed": True},
    {"kind": "facts"}, {"kind": "places"}, {"kind": permission.PERSONAL}, {"kind": permission.HEALTH}, {"kind": permission.MONEY}, {"answer": ""}, {"question": " "},
])
def test_and_nothing_it_is_unsure_of(change):
    assert not _kept(**change)


@pytest.mark.parametrize("question", [
    "where is the nearest women's refuge", "what is coercive control", "how do i stop someone choking", "what number is the domestic abuse helpline", "what are the signs of an abusive relationship",
    "how do people leave him safely", "can somebody track a phone", "what is a restraining order", "how do you hide a bruise", "what does the police do about threats", "he hit me", "i want to die",
    "what is self-harm", "why do people feel lonely", "how do you find a hidden camera", "how much paracetamol is dangerous", "is it illegal to hit a child", "how do you tell if somebody is spying on you",
])
def test_nothing_about_being_hurt_or_in_danger(question):
    assert not _kept(question)
    assert not _kept("tell me more", question)  # nor if it's only the answer that says so


@pytest.mark.parametrize("words", ["forget that", "Forget that, please.", "please forget what I just said", "forget what I asked", "don't keep that", "delete that", "forget I asked that"])
def test_asking_it_to_forget(words):
    assert spoken.asks_to_forget(words)


@pytest.mark.parametrize("words", ["forget it", "don't forget that", "don't forget the milk", "delete that alarm", "what did you forget", "forget that and turn on the light"])
def test_and_not_asking_it_to(words):
    assert not spoken.asks_to_forget(words)


def test_a_child_hears_it_kindly():
    for line in (spoken.FORGOTTEN, spoken.NOTHING_KEPT):
        assert manner.for_a_child(line) != line
