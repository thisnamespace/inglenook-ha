"""Filling in the settings as somebody would: open the menu, choose a page, and submit it."""
from custom_components.inglenook.settings_menu import PAGES, SWITCHES, is_on

_PARTS = {some.where for page in PAGES.values() for some in page} - {None}


async def opened(hass, entry, page):
    """One page, as it's first shown."""
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["type"] == "menu" and menu["menu_options"] == list(PAGES)
    return await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": page})


def boxes(form):
    """Every box on a page by its name, with what it starts as."""
    out = {}
    for marker, box in form["data_schema"].schema.items():
        inside = getattr(box, "schema", None)
        out.update({str(each): each.default() if callable(getattr(each, "default", None)) else None for each in (inside.schema if hasattr(inside, "schema") else [marker])})
    return out


def box(form, name):
    """One box, wherever it is on the page."""
    for marker, each in form["data_schema"].schema.items():
        inside = getattr(each, "schema", None)
        for key, found in (inside.schema if hasattr(inside, "schema") else {marker: each}).items():
            if key == name:
                return found
    raise KeyError(name)


def _for(page, given):
    out = {}
    for some in PAGES[page]:
        part = {key: value for key, value in given.items() if key not in _PARTS} if some.where is None else given.get(some.where)
        if picked := {key: value for key, value in (part or {}).items() if some.keys is None or key in some.keys}:
            (out.setdefault(some.under, {}) if some.under else out).update(picked)
    return out


async def save(hass, entry, given):
    """Settings by where they're kept, put in on whichever pages they're on. What the last page
    said: the menu if it was kept, or the form again with what was wrong."""
    done = None
    for page in PAGES:
        if not (typed := _for(page, given)):
            continue
        form = await opened(hass, entry, page)
        if page in SWITCHES and not is_on(page, entry.options) and typed.get("on"):
            form = await hass.config_entries.options.async_configure(form["flow_id"], {"on": True})
            assert form["type"] == "form" and not form["errors"]
        done = await hass.config_entries.options.async_configure(form["flow_id"], typed)
        await hass.async_block_till_done()
        if done["type"] == "form":
            return done
    return done
