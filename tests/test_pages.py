"""Turning the family's screen to a page."""
import pytest

from custom_components.inglenook.pages import REST, _SPOKEN, _PAGES, asked_for_page


@pytest.mark.parametrize(
    "said, page",
    [
        ("show me the meal plan", "meals"), ("Can you show us the week on the screen please", "week"),
        ("open the shopping list", "shopping"), ("show me what's on the fridge", "pinned"),
        ("go to chores", "chores"), ("show me what's playing", "playing"), ("show today", "today"), ("go back to the corkboard", REST),
        # The whole sentence, or nothing
        ("show me the meal plan and unlock the front door", None), ("open the front door", None),
        ("show me the front door", None), ("add milk to the shopping list", None),
        ("what's on the shopping list", None), ("show me my emails", None), ("the week", None),
    ],
)
def test_which_page(said, page):
    assert asked_for_page(said) == page


def test_every_page_can_be_named_aloud():
    assert set(_PAGES.values()) == set(_SPOKEN)
