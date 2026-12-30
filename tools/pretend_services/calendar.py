"""Programmes and films on their way, always in the next few days. Every title is invented."""
from datetime import timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.util import dt as dt_util

COMING = ((0, 20, "Lighthouse Street - Fog", "A ship is late, and nobody will say why."), (1, 19, "The Paper Rocket", "A boy builds a rocket out of newspaper."), (3, 21, "Lighthouse Street - Low Water", "Something turns up on the sand."), (5, 18, "Moon Harbour", "Three friends and a lighthouse."))


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    async_add_entities([OnTheWay()])


class OnTheWay(CalendarEntity):
    _attr_name = "On the way to watch"
    _attr_unique_id = "pretend_on_the_way"

    def _all(self):
        start = dt_util.start_of_local_day()
        for days, hour, title, about in COMING:
            when = dt_util.start_of_local_day(start.date() + timedelta(days=days)) + timedelta(hours=hour)
            yield CalendarEvent(start=when, end=when + timedelta(hours=1), summary=title, description=about)

    @property
    def event(self):
        return next((each for each in self._all() if each.end > dt_util.now()), None)

    async def async_get_events(self, hass, start_date, end_date):
        return [each for each in self._all() if each.end > start_date and each.start < end_date]
