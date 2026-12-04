"""Tests for _notify_targets(): the selectable-entries builder behind the
"Cibles de notification par defaut" (and per-person) target picker.

Regression covered here: integrations that migrated to the notify domain
entity platform (e.g. Telegram bot, whose notify.send_message action is
used with a notify.<bot>_<chat> entity) no longer register a legacy
notify.<platform> service. Before this fix, _notify_targets() only read
hass.services.async_services()["notify"], so such a target was invisible
in the picker even when fully configured on the user's instance - this
was reported on the community forum for Telegram specifically.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from custom_components.anniversary_celebration.config_flow import _notify_targets


def _fake_state(entity_id, name=None):
    state = MagicMock()
    state.entity_id = entity_id
    state.name = name
    return state


def _fake_hass(services=None, notify_states=None):
    hass = MagicMock()
    hass.services.async_services.return_value = {"notify": services or {}}
    hass.states.async_all.return_value = notify_states or []
    return hass


def test_legacy_services_only_unchanged():
    """Regression: the pre-existing service-based targets keep working."""
    hass = _fake_hass(services={"mobile_app_iphone_fred": object()})
    options = _notify_targets(hass)
    assert options == [
        {"value": "notify.mobile_app_iphone_fred", "label": "notify.mobile_app_iphone_fred"}
    ]


def test_notify_entity_with_no_matching_service_is_listed():
    """The bug: a notify entity (Telegram-style) with no sibling service."""
    hass = _fake_hass(
        services={},
        notify_states=[_fake_state("notify.telegram_bot_chat", name="Telegram (Fred)")],
    )
    options = _notify_targets(hass)
    assert options == [
        {"value": "notify.telegram_bot_chat", "label": "Telegram (Fred) (notify.telegram_bot_chat)"}
    ]


def test_notify_entity_without_friendly_name_falls_back_to_entity_id():
    hass = _fake_hass(notify_states=[_fake_state("notify.telegram_bot_chat", name=None)])
    options = _notify_targets(hass)
    assert options == [
        {
            "value": "notify.telegram_bot_chat",
            "label": "notify.telegram_bot_chat (notify.telegram_bot_chat)",
        }
    ]


def test_services_and_entities_combined_and_deduped():
    """A service and an entity sharing the exact same value are not duplicated."""
    hass = _fake_hass(
        services={"mobile_app_iphone_fred": object()},
        notify_states=[
            _fake_state("notify.telegram_bot_chat", name="Telegram"),
            _fake_state("notify.mobile_app_iphone_fred", name="Should be deduped"),
        ],
    )
    options = _notify_targets(hass)
    values = [o["value"] for o in options]
    assert values == ["notify.mobile_app_iphone_fred", "notify.telegram_bot_chat"]


def test_no_notify_targets_at_all_returns_empty_list():
    hass = _fake_hass()
    assert _notify_targets(hass) == []


def test_services_lookup_failure_does_not_crash():
    hass = MagicMock()
    hass.services.async_services.side_effect = Exception("boom")
    hass.states.async_all.return_value = [_fake_state("notify.telegram_bot_chat", name="Telegram")]
    options = _notify_targets(hass)
    assert options == [
        {"value": "notify.telegram_bot_chat", "label": "Telegram (notify.telegram_bot_chat)"}
    ]


def test_states_lookup_failure_does_not_crash():
    hass = _fake_hass(services={"mobile_app_iphone_fred": object()})
    hass.states.async_all.side_effect = Exception("boom")
    options = _notify_targets(hass)
    assert options == [
        {"value": "notify.mobile_app_iphone_fred", "label": "notify.mobile_app_iphone_fred"}
    ]
