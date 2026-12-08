"""Tests of the notification loop (_async_check_and_notify) and its helpers.

A minimal fake hass records every service call; the real integration code
runs unchanged. asyncio.run is used so no extra pytest plugin is needed.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import custom_components.anniversary_celebration as ac

PARIS = ZoneInfo("Europe/Paris")
PHONE = "notify.mobile_app_a"
TABLET = "notify.mobile_app_b"


class Services:
    def __init__(self):
        self.calls = []
        self.failing = set()

    def has_service(self, domain, service):
        return True

    async def async_call(self, domain, service, data=None, **kwargs):
        name = f"{domain}.{service}"
        self.calls.append((name, data or {}))
        if name in self.failing:
            raise RuntimeError("injoignable")

    def count(self, name):
        return sum(1 for called, _ in self.calls if called == name)


class Store:
    def __init__(self):
        self.saved = []

    async def async_save(self, data):
        self.saved.append(data)


def person(**extra):
    data = {
        "id": "p1",
        "first_name": "Marie",
        "last_name": "Dupont",
        "birth_date": "1990-05-17",
        "status": "alive",
        "notify_times": ["08:00:00"],
        "notify_targets": [PHONE],
    }
    data.update(extra)
    return data


@pytest.fixture
def env(monkeypatch):
    clock = {"now": datetime(2026, 5, 17, 9, 0, tzinfo=PARIS)}
    monkeypatch.setattr(ac.dt_util, "now", lambda: clock["now"])
    monkeypatch.setattr(ac, "async_dispatcher_send", lambda *args: None)
    monkeypatch.setattr(ac, "_alexa_notify_slug", lambda hass, entity_id: None)
    services = Services()
    store = Store()
    data = {"store": store, "notified": {}, "mobile_sent_today": {}, "lock": None}
    hass = SimpleNamespace(services=services, data={ac.DOMAIN: {"e1": data}})

    def run(*people):
        entry = SimpleNamespace(entry_id="e1", options={"people": list(people)})

        async def _run():
            if data["lock"] is None:
                data["lock"] = asyncio.Lock()
            await ac._async_check_and_notify(hass, entry)

        asyncio.run(_run())

    return SimpleNamespace(
        run=run, services=services, store=store, data=data, clock=clock, hass=hass
    )


def test_sends_once_and_persists(env):
    env.run(person())
    env.run(person())
    assert env.services.count(PHONE) == 1
    assert env.services.count("persistent_notification.create") == 1
    assert env.store.saved[-1]["notified"]["p1"] == {"08:00:00": "2026-05-17"}


@pytest.mark.parametrize(
    "now",
    [datetime(2026, 5, 17, 7, 59, tzinfo=PARIS), datetime(2026, 5, 18, 9, 0, tzinfo=PARIS)],
)
def test_nothing_before_time_or_on_another_day(env, now):
    env.clock["now"] = now
    env.run(person())
    assert env.services.calls == []
    assert env.store.saved == []


def test_each_configured_time_is_sent(env):
    both = person(notify_times=["00:00:00", "08:00:00"])
    env.run(both)
    env.run(both)
    env.run(both)
    assert env.services.count(PHONE) == 2


def test_failing_target_is_retried_alone(env):
    two = person(notify_targets=[PHONE, TABLET])
    env.services.failing.add(TABLET)
    env.run(two)
    assert env.data["notified"].get("p1", {}) == {}
    env.services.failing.clear()
    env.run(two)
    env.run(two)
    assert env.services.count(PHONE) == 1
    assert env.services.count(TABLET) == 2
    assert env.data["notified"]["p1"] == {"08:00:00": "2026-05-17"}


def test_failing_persistent_notification_does_not_duplicate_mobile(env):
    env.services.failing.add("persistent_notification.create")
    env.run(person())
    env.run(person())
    assert env.services.count(PHONE) == 1
    assert env.services.count("persistent_notification.create") == 2


def test_death_anniversary_is_tracked_separately(env):
    dead = person(status="deceased", death_date="2020-05-17")
    env.run(dead)
    env.run(dead)
    assert env.services.count("persistent_notification.create") == 2
    assert len(env.data["notified"]) == 2


def test_failed_announcement_is_not_retried(env):
    spoken = person(
        notify_times=["10:00:00"],
        announce_time="08:00:00",
        announce_targets=["media_player.salon"],
        announce_tts_entity="tts.x",
        announce_birthday=True,
    )
    env.services.failing.add("tts.speak")
    env.run(spoken)
    env.run(spoken)
    assert env.services.count("tts.speak") == 1


def test_overlapping_check_is_skipped(env):
    entry = SimpleNamespace(entry_id="e1", options={"people": [person()]})

    async def _run():
        env.data["lock"] = asyncio.Lock()
        async with env.data["lock"]:
            await ac._async_check_and_notify(env.hass, entry)

    asyncio.run(_run())
    assert env.services.calls == []


def test_volume_restored_once_for_two_announcements(env, monkeypatch):
    real_sleep = asyncio.sleep

    async def _no_wait(delay):
        await real_sleep(0.01)

    monkeypatch.setattr(ac.asyncio, "sleep", _no_wait)
    env.hass.states = SimpleNamespace(
        get=lambda entity_id: SimpleNamespace(attributes={"volume_level": 0.2})
    )

    async def _run():
        tasks = []
        env.hass.async_create_task = lambda coro: tasks.append(asyncio.ensure_future(coro))
        for message in ("un", "deux"):
            await ac._async_speak(env.hass, "tts.x", ["media_player.salon"], message, volume=0.5)
        await asyncio.gather(*tasks)

    asyncio.run(_run())
    levels = [d["volume_level"] for n, d in env.services.calls if n == "media_player.volume_set"]
    assert levels == [0.5, 0.5, 0.2]


def test_legacy_storage_is_migrated():
    assert ac._migrate_slot_map({"p1": "2026-05-17"}) == {"p1": {"0": "2026-05-17"}}
    assert ac._migrate_mobile_sent_map({"p1": "2026-05-17"}) == {"p1": {}}
    assert ac._migrate_mobile_sent_map({"p1": {"0": "2026-05-17"}}) == {"p1": {"0": {}}}
