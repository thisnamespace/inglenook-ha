"""Private words are swapped for aliases before a question leaves the house, and
swapped back in the answer. Invented names and places only."""
import pytest

from custom_components.inglenook.shield import Shield


def shield(people=("Sam", "Ella Brook", "Will"), places=("Hilltop School",), words=("Brook", "Larkfield")):
    return Shield(people=people, places=places, words=words)


@pytest.mark.parametrize(
    "said, sent",
    [
        ("what should Sam cook tonight", "what should Person A cook tonight"),
        ("what should sam cook tonight", "what should Person A cook tonight"),
        ("a present for Sam's birthday", "a present for Person A's birthday"),
        ("are Sam and Ella old enough", "are Person A and Person B old enough"),
        ("is Sam taller than Sam was", "is Person A taller than Person A was"),
        ("how far is Sam from Hilltop School", "how far is Person A from Place A"),
        ("films near Larkfield", "films near Place A"),
        # The full name goes before its parts, so no surname is left behind
        ("who is Ella Brook", "who is Person A"),
        ("email me at sam.b@example.com about it", "email me at Contact A about it"),
        ("who called from 07700 900123", "who called from Contact A"),
        ("what is near ZZ99 9ZZ", "what is near Place A"),
        ("what is near zz999zz", "what is near Place A"),
    ],
)
def test_private_words_are_hidden(said, sent):
    assert shield().hide(said) == sent


@pytest.mark.parametrize(
    "said",
    [
        "what's the weather in Paris",  # a place someone asks about isn't private
        "how do I make a sandwich",  # not Sam
        "how many grams in 6 ounces",
        "what is 350 fahrenheit in celsius",
        "what happened in 1066",
        "who won the 2026 final 3 2",
        "Will it rain tomorrow",
        "will it rain tomorrow",
        "how much is a 2030 calendar",
    ],
)
def test_ordinary_questions_are_untouched(said):
    assert shield().hide(said) == said


@pytest.mark.parametrize(
    "said, sent",
    [
        ("what would Will like for his birthday", "what would Person A like for his birthday"),
        ("find Will's favourite recipe", "find Person A's favourite recipe"),
        ("find will's favourite recipe", "find Person A's favourite recipe"),
    ],
)
def test_a_name_that_is_also_a_word(said, sent):
    assert shield().hide(said) == sent


def test_the_answer_uses_the_real_words():
    s = shield()
    s.hide("what should Sam and Ella eat near Larkfield")
    assert s.reveal("Person A and Person B could try Place A's cafe.") == (
        "Sam and Ella could try Larkfield's cafe."
    )


def test_an_alias_nobody_gave_is_left_alone():
    s = shield()
    s.hide("what should Sam eat")
    assert s.reveal("Person B is new. Person A isn't.") == "Person B is new. Sam isn't."


def test_what_is_spoken_like_an_alias_is_not_changed():
    s = shield()
    assert s.reveal("Take Person A for example.") == "Take Person A for example."


def test_more_than_26_people():
    names = [f"Zed{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(30)]
    s = Shield(people=names, places=(), words=())
    said = " ".join(names)
    sent = s.hide(said)
    assert not any(name in sent for name in names)
    assert s.reveal(sent) == said


@pytest.mark.parametrize("blank", ["", " ", "a"])
def test_a_blank_word_hides_nothing(blank):
    s = Shield(people=(blank,), places=(blank,), words=(blank,))
    assert s.hide("a b c") == "a b c"


def test_an_ordinary_zone_name_is_not_swapped():
    s = Shield(people=(), places=("Work", "Home"), words=())
    assert s.hide("how do magnets work at home") == "how do magnets work at home"


def test_an_ordinary_word_the_owner_typed_is():
    assert Shield(people=(), places=(), words=("Park",)).hide("near the park") == "near the Place A"


@pytest.mark.parametrize(
    "said",
    [
        "what can we do in London",
        "weather in Brighton",
        "what's the weather in brighton for our trip",
        "what time does Hilltop School open",
        "is there any live music in Brighton",
        "who is playing live in Brighton tonight",
    ],
)
def test_a_place_on_its_own_is_sent_even_if_it_is_a_zone_at_home(said):
    # Hiding it would make the question pointless, and it says nothing about anyone.
    s = Shield(people=("Sam",), places=("London", "Brighton", "Hilltop School"), words=("Brook",))
    assert s.hide(said) == said


@pytest.mark.parametrize(
    "said, sent",
    [
        ("what can Sam do in Brighton", "what can Person A do in Place A"),
        ("is Brighton nice, we live in Brighton", "is Place A nice, we live in Place A"),
        ("I live near Brighton", "I live near Place A"),
        ("my aunt lives in Brighton", "my aunt lives in Place A"),
        ("we're living in Brighton", "we're living in Place A"),
    ],
)
def test_the_same_place_is_hidden_when_it_is_tied_to_someone(said, sent):
    assert Shield(people=("Sam",), places=("Brighton",), words=()).hide(said) == sent


def test_a_place_that_is_not_stored_stays_even_beside_a_name():
    s = Shield(people=("Sam",), places=("Brighton",), words=())
    assert s.hide("what would Sam like in London") == "what would Person A like in London"
