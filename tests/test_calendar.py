"""Tests for the read-only calendar entity.

Pure date logic (util.calendar_occurrences) is tested directly. The
entity itself is tested through the real Home Assistant classes, plus
structural checks that guard the no-regression promises: the bundled
card must never mistake the calendar for a person, and the existing
sensor platform must stay registered.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

PKG = Path(__file__).resolve().parent.parent / "custom_components" / "anniversary_celebration"
PARIS = ZoneInfo("Europe/Paris")


def person(pid="p1", first="Marie", last="Dupont", birth="1990-05-17", status="alive", death=None):
    p = {"id": pid, "first_name": first, "last_name": last, "birth_date": birth, "status": status}
    if death:
        p["death_date"] = death
    return p


def test_birthday_occurrence_and_age(util):
    occ = util.calendar_occurrences([person()], date(2026, 1, 1), date(2026, 12, 31))
    assert len(occ) == 1
    assert occ[0]["date"] == date(2026, 5, 17)
    assert occ[0]["years"] == 36
    assert occ[0]["kind"] == "birthday"
    assert occ[0]["uid"] == "p1-birthday-2026"
    assert "36 ans" in occ[0]["summary"] and "Marie Dupont" in occ[0]["summary"]


def test_range_bounds_are_inclusive(util):
    p = [person()]
    assert len(util.calendar_occurrences(p, date(2026, 5, 17), date(2026, 5, 17))) == 1
    assert util.calendar_occurrences(p, date(2026, 5, 18), date(2026, 12, 31)) == []
    assert util.calendar_occurrences(p, date(2026, 1, 1), date(2026, 5, 16)) == []
    assert util.calendar_occurrences(p, date(2026, 12, 31), date(2026, 1, 1)) == []


def test_multi_year_range(util):
    occ = util.calendar_occurrences([person()], date(2026, 1, 1), date(2028, 12, 31))
    assert [o["years"] for o in occ] == [36, 37, 38]


def test_birth_year_is_not_an_anniversary(util):
    p = [person(birth="2026-03-10")]
    assert util.calendar_occurrences(p, date(2026, 1, 1), date(2027, 12, 31))[0]["years"] == 1
    assert [
        o["date"].year for o in util.calendar_occurrences(p, date(2026, 1, 1), date(2027, 12, 31))
    ] == [2027]


def test_singular_year(util):
    occ = util.calendar_occurrences(
        [person(birth="2025-03-10")], date(2026, 1, 1), date(2026, 12, 31)
    )
    assert "1 an" in occ[0]["summary"] and "1 ans" not in occ[0]["summary"]


def test_feb_29_moves_to_mar_1_in_non_leap_year(util):
    p = [person(birth="2000-02-29")]
    assert util.calendar_occurrences(p, date(2026, 1, 1), date(2026, 12, 31))[0]["date"] == date(
        2026, 3, 1
    )
    assert util.calendar_occurrences(p, date(2028, 1, 1), date(2028, 12, 31))[0]["date"] == date(
        2028, 2, 29
    )


def test_matches_existing_next_anniversary_rule(util):
    # The calendar must agree with the sensor's own "next anniversary".
    birth = date(2000, 2, 29)
    today = date(2026, 1, 15)
    occ = util.calendar_occurrences([person(birth="2000-02-29")], today, date(2027, 12, 31))
    assert occ[0]["date"] == util.next_anniversary(birth, today)


def test_deceased_gets_souvenir_and_death_events(util):
    p = [person(status="deceased", birth="1950-03-01", death="2020-06-10")]
    occ = util.calendar_occurrences(p, date(2026, 1, 1), date(2026, 12, 31))
    assert [(o["kind"], o["date"], o["years"]) for o in occ] == [
        ("birthday", date(2026, 3, 1), 76),
        ("death", date(2026, 6, 10), 6),
    ]
    assert "aurait eu 76 ans" in occ[0]["summary"]
    assert "décès" in occ[1]["summary"]


def test_death_date_ignored_for_alive_person(util):
    p = [person(status="alive", death="2020-06-10")]
    assert [
        o["kind"] for o in util.calendar_occurrences(p, date(2026, 1, 1), date(2026, 12, 31))
    ] == ["birthday"]


def test_invalid_data_is_skipped_not_fatal(util):
    people = [
        person(pid="bad1", birth="not-a-date"),
        {"first_name": "NoId", "birth_date": "1990-01-01"},
        person(pid="bad2", status="deceased", death="garbage"),
        person(pid="ok"),
    ]
    occ = util.calendar_occurrences(people, date(2026, 1, 1), date(2026, 12, 31))
    assert {o["person"]["id"] for o in occ} == {"bad2", "ok"}
    assert all(o["kind"] == "birthday" for o in occ)


def test_sorted_by_date(util):
    people = [person(pid="a", birth="1990-09-01"), person(pid="b", birth="1990-02-01")]
    occ = util.calendar_occurrences(people, date(2026, 1, 1), date(2026, 12, 31))
    assert [o["person"]["id"] for o in occ] == ["b", "a"]


def test_no_people(util):
    assert util.calendar_occurrences([], date(2026, 1, 1), date(2026, 12, 31)) == []


# --- Structural guards (no regression on existing features) -------------


def test_platforms_keep_sensor_and_add_calendar():
    src = (PKG / "const.py").read_text(encoding="utf-8")
    assert 'PLATFORMS = ["sensor", "calendar"]' in src


def test_calendar_entity_never_carries_the_card_marker():
    # The card selects every entity with attributes.attribution == ATTRIBUTION.
    src = (PKG / "calendar.py").read_text(encoding="utf-8")
    assert "ATTRIBUTION" not in src and "_attr_attribution" not in src
    assert "extra_state_attributes" not in src


def test_calendar_is_read_only():
    src = (PKG / "calendar.py").read_text(encoding="utf-8")
    for name in ("async_create_event", "async_delete_event", "async_update_event"):
        assert name not in src


# --- Entity behaviour through the real Home Assistant classes -----------

pytest.importorskip("homeassistant")


@pytest.fixture
def paris_tz():
    """Home Assistant's own time zone, as configured on a real install."""
    from homeassistant.util import dt as dt_util

    previous = dt_util.DEFAULT_TIME_ZONE
    dt_util.set_default_time_zone(PARIS)
    yield
    dt_util.set_default_time_zone(previous)


def _entity(people):
    from custom_components.anniversary_celebration.calendar import AnniversaryCalendar

    entry = SimpleNamespace(entry_id="e1", options={"people": people})
    return AnniversaryCalendar(entry)


def get(ent, *args):
    return asyncio.run(ent.async_get_events(None, *args))


def test_entity_identity():
    ent = _entity([])
    assert ent.unique_id == "e1_calendar"
    assert ent.event is None


def test_async_get_events_all_day_semantics(paris_tz):
    ent = _entity([person()])
    start = datetime(2026, 5, 1, tzinfo=PARIS)
    end = datetime(2026, 6, 1, tzinfo=PARIS)
    events = get(ent, start, end)
    assert len(events) == 1
    ev = events[0]
    assert ev.start == date(2026, 5, 17) and ev.end == date(2026, 5, 18)
    assert ev.all_day and ev.uid == "p1-birthday-2026"


def test_range_end_is_exclusive_and_start_overlaps(paris_tz):
    ent = _entity([person()])
    # Range ending exactly at midnight of the birthday: event not included.
    assert get(ent, datetime(2026, 5, 1, tzinfo=PARIS), datetime(2026, 5, 17, tzinfo=PARIS)) == []
    # Range starting exactly at the end of the all-day event: not included.
    assert get(ent, datetime(2026, 5, 18, tzinfo=PARIS), datetime(2026, 6, 1, tzinfo=PARIS)) == []
    # Range starting mid-day on the birthday still overlaps it.
    mid = datetime(2026, 5, 17, 15, 0, tzinfo=PARIS)
    assert len(get(ent, mid, datetime(2026, 5, 20, tzinfo=PARIS))) == 1
