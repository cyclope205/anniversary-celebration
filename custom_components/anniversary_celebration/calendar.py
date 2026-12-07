"""Calendar platform for Anniversary Celebration — one read-only calendar.

Every birthday, "souvenir" (deceased person's birthday) and death
anniversary is exposed as an all-day event, computed on the fly from the
people list (see util.calendar_occurrences). Nothing is stored or written
to any other calendar, so editing or removing a person is reflected
immediately and leaves nothing behind.

Deliberately NOT given the "attribution" attribute: the bundled Lovelace
card builds its list from every entity carrying it, and this entity is not
a person.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import CONF_PEOPLE
from .util import calendar_occurrences

# How far ahead the "next event" is searched: always finds one within a
# year, plus a margin so a Feb-29 -> Mar-1 shift can never leave a gap.
_LOOKAHEAD_DAYS = 400


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([AnniversaryCalendar(entry)])


def _to_event(occurrence: dict) -> CalendarEvent:
    day = occurrence["date"]
    return CalendarEvent(
        start=day,
        end=day + timedelta(days=1),
        summary=occurrence["summary"],
        uid=occurrence["uid"],
    )


class AnniversaryCalendar(CalendarEntity):
    """Read-only calendar of every configured anniversary."""

    _attr_has_entity_name = True
    _attr_name = "Anniversary Celebration"
    _attr_icon = "mdi:cake-variant"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_calendar"

    def _people(self) -> list[dict]:
        return list(self._entry.options.get(CONF_PEOPLE, []))

    @property
    def event(self) -> CalendarEvent | None:
        """Today's event if any, otherwise the next upcoming one."""
        today = dt_util.now().date()
        occurrences = calendar_occurrences(
            self._people(), today, today + timedelta(days=_LOOKAHEAD_DAYS)
        )
        return _to_event(occurrences[0]) if occurrences else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Events overlapping [start_date, end_date) (end is exclusive).

        An all-day event on day D spans [D 00:00, D+1 00:00) in the Home
        Assistant time zone, so it overlaps the range when
        start_of_day(D) < end_date and start_of_day(D+1) > start_date.
        """
        first = dt_util.as_local(start_date).date() - timedelta(days=1)
        last = dt_util.as_local(end_date).date() + timedelta(days=1)
        events = []
        for occ in calendar_occurrences(self._people(), first, last):
            day_start = dt_util.start_of_local_day(occ["date"])
            day_end = dt_util.start_of_local_day(occ["date"] + timedelta(days=1))
            if day_start < end_date and day_end > start_date:
                events.append(_to_event(occ))
        return events
