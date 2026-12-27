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
        ("how far is Hilltop School", "how far is Place A"),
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
