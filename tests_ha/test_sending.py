"""Sending the picture of the week to a TV, with an action that stands in for one. No TV
is involved, so what a real one does with it isn't known from this."""
import asyncio
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.core import SupportsResponse
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from speakers import Clock
from test_day import home  # noqa: F401  (a fixture)
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook.const import CONF_SCREEN, CONF_SCREEN_PICTURE, CONF_SCREEN_SEND, CONF_SCREEN_SEND_TV, DOMAIN
from custom_components.inglenook.sending import NOT_SENT

pytestmark = pytest.mark.usefixtures("no_provider")
TV = "media_player.wall"
SEND = [
    {"action": "frame.upload", "data": {"file": "{{ picture }}"}, "response_variable": "sent"},
    {"action": "frame.show", "data": {"id": "{{ sent.id }}"}},
    {
        "if": [{"condition": "template", "value_template": "{{ before is not none }}"}],
        "then": [{"action": "frame.delete", "data": {"id": "{{ before.id }}"}}],
    },
]


class Frame:
    def __init__(self, hass):
        self.did, self.on_it, self.wrong = [], [], None
        hass.services.async_register("frame", "upload", self._upload, supports_response=SupportsResponse.ONLY)
        hass.services.async_register("frame", "show", lambda call: self.did.append(("show", call.data["id"])))
        hass.services.async_register("frame", "delete", lambda call: self.on_it.remove(call.data["id"]))

    async def _upload(self, call):
        if self.wrong == "raises":
            raise RuntimeError("asleep")
        if self.wrong:
            return {"wall": {"error": self.wrong}}
        path = Path(call.data["file"])
        self.did.append(("upload", path, path.stat().st_size))
        name = f"MY-{len(self.did)}"
        self.on_it.append(name)
        return {"id": name}


@pytest.fixture
async def wall(hass, screen, monkeypatch, tmp_path):  # noqa: F811
    hass.config.media_dirs = {"local": str(tmp_path)}
    clock = Clock(monkeypatch)
    clock.at = dt_util.utcnow()

    async def start(tv=TV, state="on", art="on", send=SEND):
        frame = Frame(hass)
        hass.states.async_set(TV, state, {"art_mode_status": art} if art else {})
        kept = {**PICKED, CONF_SCREEN_PICTURE: True, CONF_SCREEN_SEND: send, **({CONF_SCREEN_SEND_TV: tv} if tv else {})}
        ask, family, chores = await screen(kept)

        async def later(**gone):
            clock.tick(timedelta(**gone))
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done(wait_background_tasks=True)

        await later(seconds=31)
        return frame, later, chores, family

    return start


def _uploads(frame):
    return [each for each in frame.did if each[0] == "upload"]


async def test_it_is_uploaded_shown_and_the_old_one_deleted(hass, wall, hass_storage):
    frame, later, _, family = await wall()
    (sent,) = _uploads(frame)
    assert sent[1].name == "week.jpg" and sent[2] > 100_000
    assert frame.did[1] == ("show", "MY-1") and frame.on_it == ["MY-1"]
    family._titles = ("Football",)
    await later(minutes=11)
    await later(minutes=11)
    assert len(_uploads(frame)) == 2
    assert frame.on_it == ["MY-3"]  # the first has gone from the TV
    await later(minutes=11)
    assert len(_uploads(frame)) == 2  # nothing changed, so nothing is sent
    assert [v["data"] for k, v in hass_storage.items() if k.endswith(".sent")] == [{"sent": {"id": "MY-3"}}]


@pytest.mark.parametrize("state, art", [("on", "off"), ("playing", None), ("off", None), ("unavailable", None), ("standby", None)])
async def test_it_waits_for_a_good_moment(hass, wall, state, art):
    frame, later, _, _ = await wall(state=state, art=art)
    for _ in range(3):
        await later(hours=12)
    assert frame.did == []
    assert not ir.async_get(hass).async_get_issue(DOMAIN, NOT_SENT)  # it's only waiting
    hass.states.async_set(TV, "on", {"art_mode_status": "on"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(_uploads(frame)) == 1


async def test_a_frame_that_is_only_a_frame(wall):
    frame, *_ = await wall(tv=None)
    assert len(_uploads(frame)) == 1


@pytest.mark.parametrize("wrong", ["raises", "TV unreachable"])
async def test_one_that_does_not_arrive_is_tried_again(hass, wall, wrong):
    frame, later, _, _ = await wall(send=SEND, state="off")
    frame.wrong = wrong
    hass.states.async_set(TV, "on", {"art_mode_status": "on"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not ir.async_get(hass).async_get_issue(DOMAIN, NOT_SENT)
    await later(hours=25)
    assert ir.async_get(hass).async_get_issue(DOMAIN, NOT_SENT)
    frame.wrong = None
    await later(minutes=11)
    assert len(_uploads(frame)) == 1
    assert not ir.async_get(hass).async_get_issue(DOMAIN, NOT_SENT)


async def test_the_wall_is_not_always_changing(hass, wall):
    frame, later, _, family = await wall()
    for n in range(6):
        family._titles = (f"Thing {n}",)
        hass.states.async_set("calendar.family", "on" if n % 2 else "off")
        await later(seconds=31)
    assert len(_uploads(frame)) == 1
    await later(minutes=11)
    assert len(_uploads(frame)) == 2


async def test_the_settings_refuse_what_home_assistant_would(hass, wall):
    await wall()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    given = {key: key.default() for key in form["data_schema"].schema if hasattr(key, "default") and callable(key.default)}
    given = {str(k): v for k, v in given.items() if k != "level"}
    given[CONF_SCREEN] = {**entry.options[CONF_SCREEN], CONF_SCREEN_SEND: [{"nonsense": 1}]}
    done = await hass.config_entries.options.async_configure(form["flow_id"], given)
    assert done["errors"] == {"base": "bad_action"}


async def test_removing_inglenook_removes_the_file(hass, wall, hass_storage):
    frame, *_ = await wall()
    path = _uploads(frame)[0][1]
    assert await hass.async_add_executor_job(path.exists)
    await hass.config_entries.async_remove(hass.config_entries.async_entries(DOMAIN)[0].entry_id)
    await hass.async_block_till_done()
    assert not await hass.async_add_executor_job(path.exists)
    assert not [name for name in hass_storage if name.endswith(".sent")]
    await asyncio.sleep(0)
