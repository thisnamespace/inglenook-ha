"""Phones that aren't, for tests: tools/pretend_phone, over a test's own web client."""
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from homeassistant.util import dt as dt_util
from test_day import home  # noqa: F401  (a fixture)
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook.const import CONF_PHONES, DOMAIN, PHONE
from custom_components.inglenook.home_control import ticks

sys.path.insert(0, str(Path(__file__).parents[1] / "tools/pretend_phone"))
import phone as pretend  # noqa: E402


class OverTheWeb(pretend.Phone):
    """The same phone, posting through the test's client."""

    def __init__(self, web):
        super().__init__()
        self.web = web

    async def post(self, kind, raw, **more):
        reply = await self.web.post(pretend.PATH + kind, data=raw, **more)
        return reply.status, await reply.read()

    async def ask(self, kind, body=None, **more):
        raw = self.write(kind, body or {}, t=pretend.when(dt_util.utcnow().timestamp()), **more)
        return self.read(kind, *await self.post(kind, raw))

    async def link(self, text, name="A pretend phone"):
        self.begin(pretend.read_code(text))
        answer = await self.ask("link", self.link_body(name))
        self.kept["linked"] = True
        return answer


    async def listen(self):
        """What's new of what was asked aloud. What it has goes back with the next one, as the app's would."""
        self.heard = getattr(self, "heard", {})
        said = await self.ask("spoken", getattr(self, "owed", {}))
        new = {each["id"]: self.open_said(each) for each in said["spoken"] if each["id"] not in self.heard}
        self.heard |= new
        for each in said["forget"]:
            self.heard.pop(each, None)
        self.owed = {"got": [each["id"] for each in said["spoken"]], "forgot": said["forget"]}
        return [each for its, each in new.items() if its in self.heard]


async def why(asking):
    with pytest.raises(pretend.HomeSaidNo) as found:
        await asking
    return found.value.status, found.value.why


def soon(days=1, hour=9, long=1):
    """Times as Swift writes them."""
    start = dt_util.start_of_local_day(dt_util.now().date() + timedelta(days=days)) + timedelta(hours=hour)
    return {"start": pretend.when(start.timestamp()), "end": pretend.when((start + timedelta(hours=long)).timestamp()), "all_day": False}


def ago(**since):
    return pretend.when((dt_util.utcnow() - timedelta(**since)).timestamp())


@pytest.fixture
def linked(hass, screen, hass_client_no_auth):  # noqa: F811
    """A home with the family screen on and phones allowed, and as many phones as are wanted."""

    async def start(on=True, picked=PICKED, **options):
        hass.config.internal_url = "http://192.168.1.10:8123"
        ask, family, chores = await screen(picked)
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_PHONES: {"on": on}, **options})
        await hass.async_block_till_done()
        web, flows = await hass_client_no_auth(), hass.config_entries.subentries

        async def code(person="Sam", adult=True):
            form = await flows.async_init((entry.entry_id, PHONE), context={"source": "user"})
            shown = await flows.async_configure(form["flow_id"], {"person": person, "adult": adult})

            async def answer(which):
                seen = await flows.async_configure(shown["flow_id"], {})
                assert seen["step_id"] == "asked", seen
                done = await flows.async_configure(shown["flow_id"], {"next_step_id": which})
                await hass.async_block_till_done()
                return done["reason"]

            return SimpleNamespace(text=shown["description_placeholders"]["code"], flow=shown["flow_id"], shown=shown, answer=answer)

        async def phone(person="Sam", adult=True, name="A pretend phone", kinds=(), things=()):
            one, its = OverTheWeb(web), await code(person, adult)
            await one.link(its.text, name)
            assert await its.answer("yes") == ("linked" if adult else "linked_child")
            if kinds or things:
                (sub,) = [each for each in entry.subentries.values() if each.unique_id == one.kept["phone"]]
                hass.config_entries.async_update_subentry(entry, sub, data={**sub.data, "kinds": list(kinds), "things": ticks(hass, things)})
                await hass.async_block_till_done()
            return one

        async def board():
            return (await ask())["result"]

        return SimpleNamespace(entry=entry, web=web, code=code, phone=phone, board=board, ask=ask, family=family, chores=chores)

    return start
