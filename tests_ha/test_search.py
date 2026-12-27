"""Web search and the privacy shield, through a real Home Assistant and the real
Anthropic client. Invented names, places and sites only."""
import pytest
from homeassistant.data_entry_flow import InvalidData
from test_entity import _add, _setup
from test_questions import QUESTION, _setup_hidden

from custom_components.inglenook.brain import NO_ANSWER, OFF
from custom_components.inglenook.const import (
    CONF_BLOCKED_SITES,
    CONF_CONTROLS,
    CONF_MODEL,
    CONF_PRIVATE_WORDS,
    DEFAULT_MODEL,
    DOMAIN,
)
from custom_components.inglenook.controls import DEFAULT_CONTROLS, WEB_SEARCH
from custom_components.inglenook.place_rule import ROOM_REFUSAL

SEARCHING = {CONF_CONTROLS: [*DEFAULT_CONTROLS, WEB_SEARCH]}


def _sent(provider):
    return provider.requests[-1]["messages"][0]["content"]


async def test_search_is_off_until_ticked(hass, provider):
    say, _ = await _setup_hidden(hass)
    await say(QUESTION)
    assert "tools" not in provider.requests[0]


async def test_a_search_sends_the_country_and_nothing_closer(hass, provider):
    hass.config.country = "GB"
    hass.config.location_name = "Larkfield Cottage"
    hass.config.latitude, hass.config.longitude = 12.345, 67.891
    say, _ = await _setup_hidden(hass, {**SEARCHING, CONF_BLOCKED_SITES: ["bad.example"]})
    await say("who won the football")
    (request,) = provider.requests
    assert request["tools"] == [
        {
            "type": "web_search_20250305",
            "name": "web_search",
            "max_uses": 2,
            "user_location": {"type": "approximate", "country": "GB"},
            "blocked_domains": ["bad.example"],
        }
    ]
    everything = str(request)
    for private in ("Larkfield", "12.3", "67.8", hass.config.time_zone):
        assert private not in everything


async def test_searching_without_questions_does_nothing(hass, provider):
    say, _ = await _setup_hidden(hass, {CONF_CONTROLS: ["lights", WEB_SEARCH]})
    assert await say(QUESTION) == OFF
    assert provider.requests == []


async def test_home_requests_are_still_refused_with_search_on(hass, provider):
    say, _ = await _setup_hidden(hass, SEARCHING)
    for text in ("unlock the front door", "where is Sam", "when will the house be empty"):
        assert await say(text) == ROOM_REFUSAL
    assert provider.requests == []


async def test_a_searched_answer_names_its_source(hass, provider):
    provider.content = [
        {"type": "text", "text": "Let me check."},
        {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "score"}},
        {
            "type": "web_search_tool_result",
            "tool_use_id": "s1",
            "content": [
                {
                    "type": "web_search_result",
                    "url": "https://www.sport.example/a",
                    "title": "Result",
                    "encrypted_content": "x",
                    "page_age": None,
                }
            ],
        },
        {
            "type": "text",
            "text": "They won 3-2.",
            "citations": [
                {
                    "type": "web_search_result_location",
                    "url": "https://www.sport.example/a",
                    "title": "Result",
                    "encrypted_index": "x",
                    "cited_text": "3-2",
                }
            ],
        },
    ]
    say, _ = await _setup_hidden(hass, SEARCHING)
    assert await say("what was the score") == "They won 3-2. That's from sport.example."


async def test_a_search_that_did_not_finish(hass, provider):
    provider.reply = {"text": "Let me check.", "stop_reason": "pause_turn"}
    say, _ = await _setup_hidden(hass, SEARCHING)
    assert await say("what was the score") == NO_ANSWER
    assert len(provider.requests) == 1


async def test_private_words_stay_at_home_and_come_back_in_the_answer(hass, provider):
    say, _ = await _setup_hidden(hass, {CONF_PRIVATE_WORDS: ["Larkfield"]})
    _add(hass, "person.ella", "Ella Brook", "home")
    hass.states.async_set("zone.club", "0", {"friendly_name": "Hilltop Chess Club"})
    provider.reply["text"] = "Person A might like chess at Place B."
    # The club is tied to Ella here, so it's hidden too
    reply = await say("what present would Ella like from Hilltop Chess Club near Larkfield")
    assert _sent(provider) == "what present would Person A like from Place B near Place A"
    assert reply == "Ella might like chess at Hilltop Chess Club."


@pytest.mark.parametrize(
    "text",
    [
        "what can we do in London",
        "weather in Brighton",
        "what's the weather in Brighton",
        "what's the weather like in Brighton tomorrow",
        "is it raining in Brighton",
        "what are the best museums in Paris",
    ],
)
async def test_a_place_someone_asks_about_is_sent_as_it_is(hass, provider, text):
    say, _ = await _setup_hidden(hass, SEARCHING)
    # Even with a zone of that name, and a forecast for home
    hass.states.async_set("zone.brighton", "0", {"friendly_name": "Brighton"})
    hass.states.async_set("zone.london", "0", {"friendly_name": "London"})
    _add(hass, "weather.home", "Forecast", "sunny", temperature=5)
    await say(text)
    assert _sent(provider) == text
    assert provider.requests[-1]["tools"]


@pytest.mark.parametrize(
    "typed, kept",
    [
        (["https://www.Example.com/news", "b.example"], ["example.com", "b.example"]),
        (["not a site"], None),
    ],
)
async def test_blocked_sites_are_tidied_or_refused(hass, no_provider, typed, kept):
    await _setup(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    done = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_BLOCKED_SITES: typed}
    )
    if kept is None:
        assert done["errors"] == {CONF_BLOCKED_SITES: "bad_site"}
    else:
        assert entry.options[CONF_BLOCKED_SITES] == kept


# --- choosing the model -----------------------------------------------------

async def test_the_model_picked_in_the_form_is_the_one_used(hass, provider):
    say, _ = await _setup_hidden(hass, SEARCHING)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_MODEL: "claude-sonnet-5-6"}
    )
    await hass.async_block_till_done()
    await say(QUESTION)
    assert provider.requests[-1]["model"] == "claude-sonnet-5-6"


async def test_the_form_takes_only_models_on_the_list(hass, no_provider):
    await _setup(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            form["flow_id"], {CONF_MODEL: "typed-by-hand"}
        )


async def test_a_model_no_longer_on_the_list_falls_back(hass, provider):
    say, _ = await _setup_hidden(hass, {CONF_MODEL: "claude-retired"})
    await say(QUESTION)
    assert provider.requests[-1]["model"] == DEFAULT_MODEL
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    done = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert done["type"] == "create_entry"
