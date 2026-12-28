"""Reading a recipe the model laid out, and moving through it by voice."""
import pytest

from custom_components.inglenook.brain import request_for
from custom_components.inglenook.recipes import Cooking, asked_for, asked_to_close, on_screen, read, turned

LAID_OUT = """Title: Fish pie
Serves: 4
Time: 1 hour
Ingredients:
- 600 g floury potatoes
- 400 g mixed fish
Steps:
1. Boil the potatoes for 15 minutes.
2. Poach the fish.
3. Bake at 200C, gas mark 6, for 30 minutes.
"""


@pytest.mark.parametrize(
    "said, yes",
    [
        ("show me a recipe for fish pie", True), ("Can you find us an easy pancake recipe?", True),
        ("show me how to make pancakes", True), ("I want to see a recipe for soup please", True),
        ("give me a quick recipe using leftover chicken", True),
        ("show me the recipe", False), ("show me the fish pie recipe", True), ("bring up my recipe", False), ("show me the meal plan", False), ("what's a roux", False),
        ("how long do you boil an egg", False), ("add recipe cards to the shopping list", False),
        ("show me the front door", False),
    ],
)
def test_what_asks_for_a_recipe(said, yes):
    assert asked_for(said) is yes


def test_a_recipe_is_read():
    recipe = read(LAID_OUT, ("example.com",))
    assert (recipe.title, recipe.serves, recipe.time) == ("Fish pie", "4", "1 hour")
    assert recipe.ingredients == ("600 g floury potatoes", "400 g mixed fish")
    assert recipe.steps[2] == "Bake at 200C, gas mark 6, for 30 minutes."
    assert recipe.sites == ("example.com",)


def test_it_does_not_mind_a_little_mess():
    messy = LAID_OUT.replace("Title:", "**Title:**").replace("Steps:", "## Method:").replace("1. ", "1) ").replace("- ", "• ")
    recipe = read("Here you go.\n\n" + messy)
    assert recipe.title == "Fish pie" and len(recipe.ingredients) == 2
    assert recipe.steps[0] == "Boil the potatoes for 15 minutes."


@pytest.mark.parametrize("missing", ["Title: Fish pie", "Ingredients:", "Steps:"])
def test_anything_missing_and_it_is_not_a_recipe(missing):
    assert read(LAID_OUT.replace(missing, "")) is None


def test_a_page_cannot_fill_the_screen():
    long = LAID_OUT + "\n".join(f"{n}. More" for n in range(4, 400))
    recipe = read(long.replace("Poach the fish.", "x" * 5000))
    assert len(recipe.steps) == 30 and len(recipe.steps[1]) <= 401


def test_moving_through_it():
    cooking = Cooking(read(LAID_OUT), 0)
    for said, reply in [
        ("say that again", "Step 1. Boil the potatoes for 15 minutes."),
        ("next step", "Step 2. Poach the fish."),
        ("go back a step", "Step 1. Boil the potatoes for 15 minutes."),
        ("what's step three", "Step 3. Bake at 200C, gas mark 6, for 30 minutes."),
        ("next", "That was the last step. Enjoy it."),
        ("step 9", "There are 3 steps."),
        ("read me the ingredients", "600 g floury potatoes, 400 g mixed fish."),
        ("the first step", "Step 1. Boil the potatoes for 15 minutes."),
        ("show me the recipe again", "Here is Fish pie."),
    ]:
        assert turned(said, cooking) == reply, said
    for other in ("next song", "turn off the oven", "how long do potatoes take", "show me the week", "done"):
        assert turned(other, cooking) is None, other


@pytest.mark.parametrize("said, yes", [("close the recipe", True), ("we're finished with that recipe", True), ("close the blinds", False)])
def test_putting_it_away(said, yes):
    assert asked_to_close(said) is yes


def test_it_says_what_it_cannot_check():
    assert "allergies" in on_screen(read(LAID_OUT))
    assert "grown-up" in on_screen(read(LAID_OUT), child=True)


def test_a_recipe_is_asked_for_in_one_layout_and_a_child_still_gets_a_childs():
    asked = request_for("fish pie recipe", None, recipe=True)
    assert "Ingredients:" in asked["system"] and "young child" not in asked["system"]
    assert "young child" in request_for("fish pie recipe", None, listener="younger", recipe=True)["system"]
    assert "Ingredients:" not in request_for("how tall is a giraffe", None)["system"]
