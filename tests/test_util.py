"""Unit tests for the pure date-math helpers in util.py.

These functions are the reliability-critical core of the integration:
they decide, every minute, whether "today" is someone's anniversary.
A bug here would mean a missed or duplicated notification.
"""

from __future__ import annotations

from datetime import date

import pytest


def test_parse_birth_date(util):
    assert util.parse_birth_date("1990-05-17") == date(1990, 5, 17)


def test_parse_flexible_date_iso(util):
    assert util.parse_flexible_date("1949-11-12") == date(1949, 11, 12)


def test_parse_flexible_date_slash_dmy(util):
    # The exact case that motivated this parser: typing an old date
    # (e.g. 1949) instead of clicking "previous month" dozens of times.
    assert util.parse_flexible_date("12/11/1949") == date(1949, 11, 12)


def test_parse_flexible_date_dash_dmy(util):
    assert util.parse_flexible_date("12-11-1949") == date(1949, 11, 12)


def test_parse_flexible_date_dot_dmy(util):
    assert util.parse_flexible_date("12.11.1949") == date(1949, 11, 12)


def test_parse_flexible_date_slash_ymd(util):
    assert util.parse_flexible_date("1949/11/12") == date(1949, 11, 12)


def test_parse_flexible_date_strips_whitespace(util):
    assert util.parse_flexible_date("  1949-11-12  ") == date(1949, 11, 12)


def test_parse_flexible_date_rejects_garbage(util):
    with pytest.raises(ValueError):
        util.parse_flexible_date("not a date")


def test_parse_flexible_date_rejects_empty(util):
    with pytest.raises(ValueError):
        util.parse_flexible_date("")


def test_next_anniversary_later_this_year(util):
    birth = date(1990, 12, 25)
    today = date(2026, 1, 1)
    assert util.next_anniversary(birth, today) == date(2026, 12, 25)


def test_next_anniversary_already_passed_rolls_to_next_year(util):
    birth = date(1990, 3, 1)
    today = date(2026, 11, 12)
    assert util.next_anniversary(birth, today) == date(2027, 3, 1)


def test_next_anniversary_today_is_the_day(util):
    birth = date(1980, 11, 12)
    today = date(2026, 11, 12)
    assert util.next_anniversary(birth, today) == today


def test_next_anniversary_feb29_on_non_leap_year(util):
    birth = date(2000, 2, 29)
    today = date(2026, 1, 1)  # 2026 is not a leap year
    assert util.next_anniversary(birth, today) == date(2026, 3, 1)


def test_next_anniversary_feb29_on_leap_year(util):
    birth = date(2000, 2, 29)
    today = date(2027, 6, 1)
    # 2028 is a leap year: Feb 29 exists again
    assert util.next_anniversary(birth, today) == date(2028, 2, 29)


def test_days_until_is_zero_today(util):
    birth = date(1980, 11, 12)
    today = date(2026, 11, 12)
    assert util.days_until(birth, today) == 0


def test_days_until_counts_forward(util):
    birth = date(1980, 11, 22)
    today = date(2026, 11, 12)
    assert util.days_until(birth, today) == 10


def test_days_until_never_negative_across_year_boundary(util):
    birth = date(1980, 1, 5)
    today = date(2026, 12, 30)
    assert util.days_until(birth, today) == 6


def test_current_age_before_birthday_this_year(util):
    birth = date(1990, 12, 25)
    today = date(2026, 11, 12)
    assert util.current_age(birth, today) == 35


def test_current_age_on_birthday(util):
    birth = date(1990, 11, 12)
    today = date(2026, 11, 12)
    assert util.current_age(birth, today) == 36


def test_current_age_after_birthday_this_year(util):
    birth = date(1990, 1, 1)
    today = date(2026, 11, 12)
    assert util.current_age(birth, today) == 36


def test_age_at_next_anniversary_matches_current_plus_one_before_birthday(util):
    birth = date(1990, 12, 25)
    today = date(2026, 11, 12)
    assert util.age_at_next_anniversary(birth, today) == 36
    assert util.current_age(birth, today) == 35


def test_age_at_next_anniversary_on_the_day_equals_current_age(util):
    # The HA "Anniversaries" convention this integration mirrors: on the
    # actual day, years_at_anniversary == the age just reached.
    birth = date(1960, 11, 12)
    today = date(2026, 11, 12)
    assert util.age_at_next_anniversary(birth, today) == util.current_age(birth, today)


def test_normalize_notify_times_removes_duplicate_minutes(util):
    assert util.normalize_notify_times({"notify_times": ["08:30:00", "08:30", "18:00"]}) == [
        "08:30:00",
        "18:00",
    ]


def test_normalize_notify_times_reads_legacy_fields_and_deduplicates(util):
    assert util.normalize_notify_times({"notify_time": "09:00:00", "notify_time_2": "09:00"}) == [
        "09:00:00"
    ]


def test_due_slots_returns_only_distinct_due_times(util):
    birth = date(1980, 11, 12)
    today = date(2026, 11, 12)
    times = util.normalize_notify_times({"notify_times": ["08:30:00", "08:30", "18:00"]})
    assert util.due_slots(birth, today, 9, 0, times, {}) == [0]


def test_due_slots_tracks_each_time_independently(util):
    birth = date(1980, 11, 12)
    today = date(2026, 11, 12)
    times = ["08:30:00", "18:00:00"]
    # Keyed by the time value itself, not the list index - see
    # due_slots()'s docstring (this is what the reordering regression
    # test below exercises directly).
    assert util.due_slots(birth, today, 19, 0, times, {"08:30:00": "2026-11-12"}) == [1]


def test_due_slots_survives_reordering_within_the_same_day(util):
    """Regression test: due_slots() used to key sent_slots_today by list
    INDEX ("0", "1", ...) rather than by the time value itself. If a
    person's notify_times was edited (reordered, or an entry removed)
    between two sends on the same day, that silently misattributed an
    already-sent slot's history to a different time - either skipping a
    notification that was actually still due, or resending one that had
    already gone out. Keying by the time value itself must make the
    slot's own history immune to the surrounding list being edited.
    """
    birth = date(1980, 11, 12)
    today = date(2026, 11, 12)

    # "08:30:00" already sent today, tracked by its own value.
    sent_today = {"08:30:00": "2026-11-12"}

    # The person's notify_times is now edited to put "18:00:00" first -
    # same two times, reordered. "08:30:00" must still be recognized as
    # already sent (not due again), and "18:00:00" must still be due.
    reordered_times = ["18:00:00", "08:30:00"]
    assert util.due_slots(birth, today, 19, 0, reordered_times, sent_today) == [0]

    # A third time is also inserted ahead of both - "08:30:00" must still
    # be correctly recognized as already sent regardless of its new index.
    times_with_insertion = ["12:00:00", "18:00:00", "08:30:00"]
    assert util.due_slots(birth, today, 19, 0, times_with_insertion, sent_today) == [0, 1]


def test_invalid_time_with_trailing_text_falls_back_safely(util):
    assert util._parse_hhmm("08:30:abc") == (0, 0)


def test_invalid_seconds_fall_back_safely(util):
    assert util._parse_hhmm("08:30:99") == (0, 0)


def test_merge_notify_targets_dedupes_and_preserves_order(util):
    merged = util.merge_notify_targets(
        ["notify.mobile_app_a", "notify.mobile_app_b"],
        ["notify.mobile_app_b", "notify.mobile_app_c"],
    )
    assert merged == ["notify.mobile_app_a", "notify.mobile_app_b", "notify.mobile_app_c"]


def test_merge_notify_targets_handles_empty_defaults(util):
    assert util.merge_notify_targets(["notify.mobile_app_a"], None) == ["notify.mobile_app_a"]
    assert util.merge_notify_targets(["notify.mobile_app_a"], []) == ["notify.mobile_app_a"]


def test_merge_notify_targets_handles_empty_person_targets(util):
    assert util.merge_notify_targets([], ["notify.mobile_app_a"]) == ["notify.mobile_app_a"]
    assert util.merge_notify_targets([], []) == []


def test_announcement_message_birthday_alive(util):
    person = {"first_name": "Jean", "last_name": "Dupont", "status": "alive"}
    message = util.announcement_message(
        person, "anniversary", date(1980, 11, 12), date(2026, 11, 12)
    )
    assert message == "Jean Dupont a 46 ans aujourd'hui !"


def test_announcement_message_souvenir_deceased(util):
    person = {"first_name": "Jean", "last_name": "Dupont", "status": "deceased"}
    message = util.announcement_message(
        person, "anniversary", date(1980, 11, 12), date(2026, 11, 12)
    )
    assert message == "Jean Dupont aurait eu 46 ans aujourd'hui."


def test_announcement_message_death_anniversary(util):
    person = {"first_name": "Jean", "last_name": "Dupont", "status": "deceased"}
    message = util.announcement_message(person, "death", date(2020, 11, 12), date(2026, 11, 12))
    assert message == (
        "Aujourd'hui est l'anniversaire du décès de Jean Dupont, décédé(e) il y a 6 ans."
    )


@pytest.mark.parametrize(
    ("birth_date", "ending"),
    [
        ("1951-11-12", " à l'âge de 69 ans."),
        ("1951-11-13", " à l'âge de 68 ans."),
        ("2019-11-12", " à l'âge de 1 an."),
        ("2020-07-01", " à l'âge de 4 mois."),
        ("2021-01-01", "."),
        ("", "."),
        (None, "."),
    ],
)
def test_death_message_age_at_death(util, birth_date, ending):
    person = {"first_name": "Jean", "last_name": "Dupont", "birth_date": birth_date}
    message = util.death_anniversary_message(person, date(2020, 11, 12), date(2026, 11, 12))
    assert message == (
        f"Aujourd'hui est l'anniversaire du décès de Jean Dupont, décédé(e) il y a 6 ans{ending}"
    )


def test_announcement_message_strips_missing_last_name(util):
    person = {"first_name": "Jean", "status": "alive"}
    message = util.announcement_message(
        person, "anniversary", date(1980, 11, 12), date(2026, 11, 12)
    )
    assert message == "Jean a 46 ans aujourd'hui !"
