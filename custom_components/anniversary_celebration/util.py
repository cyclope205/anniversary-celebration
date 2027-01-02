"""Date helpers for Anniversary Celebration."""

from __future__ import annotations

from datetime import date, datetime

# Deliberately no project-internal imports here (see tests/conftest.py):
# util.py is loaded directly from its file path in tests, without the
# custom_components package context, so a relative import (e.g.
# "from .const import ...") would always fail with ImportError. The field
# names below are kept as literals, in sync with the real constants of the
# same name in const.py (CONF_NOTIFY_TARGET, CONF_NOTIFY_TARGETS,
# CONF_NOTIFY_TIME, CONF_NOTIFY_TIME_2, CONF_NOTIFY_TIMES).
CONF_NOTIFY_TIME = "notify_time"
CONF_NOTIFY_TIME_2 = "notify_time_2"
CONF_NOTIFY_TIMES = "notify_times"
CONF_NOTIFY_TARGET = "notify_target"
CONF_NOTIFY_TARGETS = "notify_targets"
DEFAULT_NOTIFY_TIME = "09:00:00"

# Same reasoning as above: kept as literals, in sync with the real
# constants of the same name in const.py (CONF_FIRST_NAME, CONF_LAST_NAME,
# CONF_STATUS, STATUS_ALIVE), so announcement_message() below stays
# testable without a Home Assistant install.
CONF_FIRST_NAME = "first_name"
CONF_LAST_NAME = "last_name"
CONF_STATUS = "status"
STATUS_ALIVE = "alive"
# Same convention, for calendar_occurrences() below (CONF_PERSON_ID,
# CONF_BIRTH_DATE, CONF_DEATH_DATE, STATUS_DECEASED).
CONF_PERSON_ID = "id"
CONF_BIRTH_DATE = "birth_date"
CONF_DEATH_DATE = "death_date"
STATUS_DECEASED = "deceased"


def parse_birth_date(value: str) -> date:
    """Parse an ISO (YYYY-MM-DD) birth date string."""
    return date.fromisoformat(value)


_FLEXIBLE_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d")


def parse_flexible_date(value: str) -> date:
    """Parse a birth date typed by hand in the config flow's text field.

    The native HA date-picker calendar requires clicking back one month at
    a time to reach an old date (e.g. a 1949 birth date), which is
    impractical. The config flow therefore accepts the date as typed
    text, in ISO (YYYY-MM-DD) or common day/month/year notations, parsed
    here. Raises ValueError if nothing matches, so the caller can show a
    form error without crashing.
    """
    value = (value or "").strip()
    for fmt in _FLEXIBLE_DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {value!r}")


def next_anniversary(birth: date, today: date) -> date:
    """Return the next occurrence (today or future) of the birth month/day."""
    try:
        candidate = birth.replace(year=today.year)
    except ValueError:
        # Feb 29 on a non-leap year -> celebrate Mar 1
        candidate = date(today.year, 3, 1)
    if candidate < today:
        try:
            candidate = birth.replace(year=today.year + 1)
        except ValueError:
            candidate = date(today.year + 1, 3, 1)
    return candidate


def days_until(birth: date, today: date) -> int:
    """Days remaining until the next anniversary (0 = today)."""
    return (next_anniversary(birth, today) - today).days


def current_age(birth: date, today: date) -> int:
    """Age already reached as of today."""
    age = today.year - birth.year
    if (today.month, today.day) < (birth.month, birth.day):
        age -= 1
    return age


def age_at_next_anniversary(birth: date, today: date) -> int:
    """Age the person turns / would turn on the next anniversary."""
    nxt = next_anniversary(birth, today)
    return nxt.year - birth.year


def current_age_months(birth: date, today: date) -> int:
    """Full months elapsed since birth.

    Used to display/announce the age of a person under 1 year old in
    months rather than "0 ans", which reads as wrong/confusing for a
    newborn or young pet (reported by a user on the forum).
    """
    months = (today.year - birth.year) * 12 + (today.month - birth.month)
    if today.day < birth.day:
        months -= 1
    return max(months, 0)


def _year_unit(n: int) -> str:
    """French singular/plural for the word following an age in years.

    "1 an" (singular) vs "2 ans", "3 ans"... (plural) — French grammar,
    not just "add an s".
    """
    return "an" if n == 1 else "ans"


def _parse_hhmm(time_str: str | None) -> tuple[int, int]:
    """Parse a valid 'HH:MM' or 'HH:MM:SS' value into (hour, minute).

    Invalid values safely fall back to midnight, preserving the historical
    behavior for malformed legacy configuration while rejecting trailing
    junk and out-of-range components.
    """
    value = time_str or "00:00:00"
    parts = value.split(":")
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        return 0, 0
    try:
        hh, mm = int(parts[0]), int(parts[1])
        ss = int(parts[2]) if len(parts) == 3 else 0
    except ValueError:
        return 0, 0
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
        return 0, 0
    return hh, mm


def normalize_notify_times(person: dict) -> list[str]:
    """Return the list of configured notification times for a person.

    Reads the current CONF_NOTIFY_TIMES list field when present and
    non-empty. Otherwise falls back to the legacy singular
    CONF_NOTIFY_TIME / CONF_NOTIFY_TIME_2 fields, so people configured
    before this was a list keep working without being re-edited. Always
    returns at least one time (DEFAULT_NOTIFY_TIME as a last resort).
    """
    times = person.get(CONF_NOTIFY_TIMES)
    if not (isinstance(times, list) and times):
        times = []
        first = person.get(CONF_NOTIFY_TIME)
        if first:
            times.append(first)
        second = person.get(CONF_NOTIFY_TIME_2)
        if second:
            times.append(second)

    # Two values such as "08:30" and "08:30:00" represent the same
    # minute. Keep the first configured occurrence so it can never create
    # two notifications for the same person at the same time.
    unique_times: list[str] = []
    seen_minutes: set[tuple[int, int]] = set()
    for time_str in times:
        if not time_str:
            continue
        minute = _parse_hhmm(time_str)
        if minute not in seen_minutes:
            seen_minutes.add(minute)
            unique_times.append(time_str)

    return unique_times or [DEFAULT_NOTIFY_TIME]


def normalize_notify_targets(person: dict) -> list[str]:
    """Return the list of configured notify.* targets for a person.

    Reads the current CONF_NOTIFY_TARGETS list field when present and
    non-empty. Otherwise falls back to the legacy singular
    CONF_NOTIFY_TARGET field, so people configured before this was a
    multi-select keep notifying the same device without being re-edited.
    Returns an empty list when no target is configured at all.
    """
    targets = person.get(CONF_NOTIFY_TARGETS)
    if isinstance(targets, list) and targets:
        return [t for t in targets if t]

    legacy = person.get(CONF_NOTIFY_TARGET)
    return [legacy] if legacy else []


def should_notify(
    birth: date,
    today: date,
    now_hour: int,
    now_minute: int,
    notify_time: str | None,
    last_notified_iso: str | None,
) -> bool:
    """Decide, for this minute's recheck, whether to send the notification.

    Kept for backward compatibility with any external caller relying on
    the single-time signature. New code should use due_slots() instead,
    which supports more than one notification time per person.
    """
    if days_until(birth, today) != 0:
        return False
    if last_notified_iso == today.isoformat():
        return False
    hh, mm = _parse_hhmm(notify_time)
    return (now_hour, now_minute) >= (hh, mm)


def due_slots(
    birth: date,
    today: date,
    now_hour: int,
    now_minute: int,
    notify_times: list[str],
    sent_slots_today: dict[str, str],
) -> list[int]:
    """Return the indexes of notify_times that are due and not yet sent today.

    A slot (one configured notification time) is due when: today is the
    anniversary, the slot's time has been reached, and
    sent_slots_today doesn't already record today's ISO date for that
    slot. Returning indexes rather than a single bool lets the caller
    send each configured time independently and mark only the slots that
    actually fired, so a restart that misses one slot doesn't block the
    others, and a slot already sent today is never repeated.

    sent_slots_today is keyed by the time VALUE itself (e.g. "08:00:00"),
    not by its position in notify_times. Earlier versions keyed it by
    list index ("0", "1", ...), which silently mis-tracked a person's
    notifications (missed one, or duplicated another) if notify_times was
    ever reordered, or had an entry added/removed, between two sends on
    the same day - e.g. editing a person's times mid-afternoon on their
    own anniversary could make an already-sent 08:00 slot (now at a
    different index) look unsent, or vice versa. Keying by the time value
    itself is immune to that: a given time's own history never moves just
    because another time was added, removed, or reordered around it.
    """
    if days_until(birth, today) != 0:
        return []

    today_iso = today.isoformat()
    due: list[int] = []
    for index, time_str in enumerate(notify_times):
        hh, mm = _parse_hhmm(time_str)
        if (now_hour, now_minute) < (hh, mm):
            continue
        if sent_slots_today.get(time_str) == today_iso:
            continue
        due.append(index)
    return due


def merge_notify_targets(person_targets: list[str], default_targets: list[str] | None) -> list[str]:
    """Union of a person's own notify.* targets and the integration-level
    defaults (CONF_DEFAULT_NOTIFY_TARGETS), deduplicated while preserving
    order, so a target listed in both is only ever called once.
    """
    merged = list(person_targets) + [t for t in (default_targets or [])]
    return list(dict.fromkeys(t for t in merged if t))


def death_anniversary_message(person: dict, death: date, today: date) -> str:
    """Death-anniversary sentence, shared by the notification and the
    spoken announcement so both always say the same thing.

    The age at death ("à l'âge de 68 ans", in months under 1 year) follows
    the card's ageAtDeathLabel(); it is left out when the birth date is
    missing, unreadable or later than the death date.
    """
    full_name = f"{person.get(CONF_FIRST_NAME, '')} {person.get(CONF_LAST_NAME, '') or ''}".strip()
    years = current_age(death, today)
    message = (
        f"Aujourd'hui est l'anniversaire du décès de {full_name}, "
        f"décédé(e) il y a {years} {_year_unit(years)}"
    )
    try:
        birth = parse_birth_date(person[CONF_BIRTH_DATE])
    except (KeyError, TypeError, ValueError):
        return f"{message}."
    if birth > death:
        return f"{message}."
    age = current_age(birth, death)
    if age == 0:
        return f"{message} à l'âge de {current_age_months(birth, death)} mois."
    return f"{message} à l'âge de {age} {_year_unit(age)}."


def announcement_message(person: dict, kind: str, trigger_date: date, today: date) -> str:
    """Build the spoken-announcement text for _async_send_announcement.

    Reuses the same age/duration wording as the written notification for
    the same trigger (see __init__.py's _async_send_notification), so the
    two channels never say something different about the same event.
    kind is "death" for the death-anniversary trigger, anything else
    (normally "anniversary") for the birthday/"souvenir" trigger.
    """
    if kind == "death":
        return death_anniversary_message(person, trigger_date, today)
    full_name = f"{person.get(CONF_FIRST_NAME, '')} {person.get(CONF_LAST_NAME, '') or ''}".strip()
    years = current_age(trigger_date, today)
    if person.get(CONF_STATUS, STATUS_ALIVE) == STATUS_ALIVE:
        return f"{full_name} a {years} {_year_unit(years)} aujourd'hui !"
    return f"{full_name} aurait eu {years} {_year_unit(years)} aujourd'hui."


def anniversary_in_year(base: date, year: int) -> date:
    """Return the month/day of ``base`` in ``year`` (Feb 29 -> Mar 1).

    Same Feb-29 rule as next_anniversary(), but for an arbitrary year
    instead of "the next one from today".
    """
    try:
        return base.replace(year=year)
    except ValueError:
        return date(year, 3, 1)


def calendar_summary(person: dict, kind: str, years: int) -> str:
    """Event title for the calendar entity, same wording family as the
    notifications. kind is "death" for the death anniversary, anything
    else (normally "birthday") for the birth-date anniversary."""
    full_name = f"{person.get(CONF_FIRST_NAME, '')} {person.get(CONF_LAST_NAME, '') or ''}".strip()
    unit = _year_unit(years)
    if kind == "death":
        return f"🕯️ Anniversaire du décès de {full_name} ({years} {unit})"
    if person.get(CONF_STATUS, STATUS_ALIVE) == STATUS_ALIVE:
        return f"🎂 {full_name} — {years} {unit}"
    return f"🕯️ {full_name} aurait eu {years} {unit}"


def calendar_occurrences(people: list[dict], start: date, end: date) -> list[dict]:
    """Every anniversary falling on a day in [start, end] (both included).

    Pure date math, nothing stored: the calendar entity calls this each
    time Home Assistant asks for a time range, so a person added, edited
    or removed is reflected immediately and nothing needs cleaning up.

    One entry per occurrence: {"uid", "date", "kind", "years", "person",
    "summary"}, sorted by date then summary. ``kind`` is "birthday" (also
    used for the "souvenir" of a deceased person, exactly like the
    notifications) or "death" (only for a deceased person with a valid
    death date, same condition as the death-anniversary notification).
    The birth year itself is not an anniversary and is skipped.
    """
    if end < start:
        return []
    found: list[dict] = []
    for person in people:
        person_id = person.get(CONF_PERSON_ID)
        if not person_id:
            continue
        sources: list[tuple[str, date]] = []
        try:
            sources.append(("birthday", parse_birth_date(person[CONF_BIRTH_DATE])))
        except (KeyError, ValueError, TypeError):
            pass
        death_raw = person.get(CONF_DEATH_DATE)
        if person.get(CONF_STATUS, STATUS_ALIVE) == STATUS_DECEASED and death_raw:
            try:
                sources.append(("death", date.fromisoformat(death_raw)))
            except (ValueError, TypeError):
                pass
        for kind, base in sources:
            for year in range(start.year, end.year + 1):
                if year <= base.year:
                    continue
                day = anniversary_in_year(base, year)
                if start <= day <= end:
                    years = year - base.year
                    found.append(
                        {
                            "uid": f"{person_id}-{kind}-{year}",
                            "date": day,
                            "kind": kind,
                            "years": years,
                            "person": person,
                            "summary": calendar_summary(person, kind, years),
                        }
                    )
    found.sort(key=lambda o: (o["date"], o["summary"]))
    return found
