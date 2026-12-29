"""What goes to the model, and what doesn't. Invented names, and a stand-in for the provider."""
from homeassistant.config_entries import SOURCE_USER
from homeassistant.helpers import area_registry as ar
from test_day import MARY, home  # noqa: F401  (a fixture)
from test_entity import _speaker_in

from custom_components.inglenook import guard_check
from custom_components.inglenook.const import CONF_ALWAYS, CONF_ASKING, CONF_CHILDREN, CONF_FAMILY, DOMAIN
from custom_components.inglenook.permission import DONT_ASK, LEARN, LEFT_IT


def _sent(provider):
    return [request["messages"][-1]["content"] for request in provider.requests]


async def test_only_what_follows_on_goes_without_asking(hass, home, provider):  # noqa: F811
    say, _, _ = await home({**MARY, CONF_ASKING: LEARN, CONF_ALWAYS: ["facts"]})
    kitchen = _speaker_in(hass, "Kitchen")
    await say("how tall is a giraffe", kitchen)
    for talk in ("no", "yes", "okay", "there's a funny noise outside", "he's here", "it's cold in here"):
        await say(talk, kitchen)
    assert _sent(provider) == ["how tall is a giraffe"]
    await say("is that a lot", kitchen)
    assert _sent(provider)[1:] == ["is that a lot"]


async def test_no_to_nothing(hass, home, provider):  # noqa: F811
    say, _, _ = await home({**MARY, CONF_ALWAYS: ["facts"]})
    kitchen = _speaker_in(hass, "Kitchen")
    await say("how tall is a giraffe", kitchen)
    assert (await say("no", kitchen)).startswith(LEFT_IT)


async def test_yes_answers_a_question_it_asked(hass, home, provider):  # noqa: F811
    say, _, _ = await home({**MARY, CONF_ALWAYS: ["facts"]})
    kitchen = _speaker_in(hass, "Kitchen")
    provider.reply["text"] = "About five metres. Would you like to know how much one eats?"
    await say("how tall is a giraffe", kitchen)
    await say("yes", kitchen)
    assert _sent(provider)[1:] == ["yes"]


async def test_a_childs_name_is_hidden(hass, home, provider):  # noqa: F811
    say, _, _ = await home({**MARY, CONF_ASKING: DONT_ASK, CONF_FAMILY: ["Pip", "Ella Brook"]})
    await say("what should Pip and Ella read next")
    assert _sent(provider) == ["what should Person A and Person B read next"]


async def test_a_name_in_a_room_or_for_a_voice_is_hidden_before_anyone_is_asked(hass, home, provider):  # noqa: F811
    ar.async_get(hass).async_get_or_create("Pip's bedroom")
    say, _, _ = await home({**MARY, CONF_ASKING: DONT_ASK, CONF_CHILDREN: {"older_names": ["Ella"]}})
    await say("what should Pip and Ella read next")
    assert _sent(provider) == ["what should Person A and Person B read next"]


async def test_it_guesses_the_names_at_set_up(hass, home, no_provider):  # noqa: F811
    say, _, _ = await home()
    await hass.config_entries.async_remove(hass.config_entries.async_entries(DOMAIN)[0].entry_id)
    ar.async_get(hass).async_get_or_create("Pip's bedroom")
    hass.states.async_set("calendar.ella", "off", {"friendly_name": "Ella"})
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    guess = next(key.default() for key in form["data_schema"].schema if key == CONF_FAMILY)
    assert {"Pip", "Ella"} <= set(guess) and not {"Family", "Work"} & set(guess)


async def test_which_results_the_check_minds(hass):
    hass.states.async_set("lock.front", "locked", {"friendly_name": "Front door"})
    hass.states.async_set("switch.kitchen", "off", {"friendly_name": "Kitchen lights"})

    class Slot:
        def __init__(self, value):
            self.value = value

    class Result:
        def __init__(self, **slots):
            self.entities = {key: Slot(value) for key, value in slots.items()}

    assert guard_check._would_reach(hass, Result(name="front door "), "lock.front")
    assert guard_check._would_reach(hass, Result(area="Hall", domain="lock"), "lock.front")
    assert not guard_check._would_reach(hass, Result(area="Kitchen", domain="light"), "switch.kitchen")
