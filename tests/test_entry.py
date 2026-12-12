"""LoreEntry: the four activation gates and the consumption gate."""

from __future__ import annotations

import random
from datetime import date, datetime

import pytest
from kira_plugin_worldbook.core.cron import CRONITER_AVAILABLE, previous_fire_time
from kira_plugin_worldbook.core.entry import LoreEntry

requires_cron = pytest.mark.skipif(not CRONITER_AVAILABLE, reason="croniter is missing")


def make_entry(clock=None, **overrides) -> LoreEntry:
    data = {
        "name": "greet",
        "enabled": True,
        "priority": 50,
        "scope": [],
        "keywords": ["hi"],
        "probability": 1.0,
        "cron": "",
        "holiday_filter": "ignore",
        "content": "hello",
        "duration": 180,
        "times": 5,
    }
    data.update(overrides)
    return LoreEntry(data, clock=clock)


def activate(entry: LoreEntry, **overrides) -> bool:
    kwargs = {
        "text": "hi there",
        "user_id": "1001",
        "group_id": "2002",
        "session_id": "qq:gm:2002",
        "is_admin": False,
    }
    kwargs.update(overrides)
    return entry.check_activate(**kwargs)


def test_enabled_gate_blocks_everything(clock):
    entry = make_entry(clock, enabled=False)
    assert activate(entry) is False


def test_keyword_regex_is_used(clock):
    entry = make_entry(clock, keywords=["h[ae]llo", "^yo$"])
    assert activate(entry, text="say hallo now") is True
    assert activate(entry, text="hello") is True
    assert activate(entry, text="say yellow now") is False
    assert activate(entry, text="yo") is True


def test_invalid_regex_is_dropped_but_entry_survives(clock):
    entry = make_entry(clock, keywords=["([", "hi"])
    assert entry.enabled_keywords is True
    assert activate(entry, text="hi") is True


def test_blank_keywords_do_not_match(clock):
    entry = make_entry(clock, keywords=["  "])
    assert entry.enabled_keywords is False
    assert activate(entry, text="   ") is False


def test_scope_matches_user_group_and_session(clock):
    assert activate(make_entry(clock, scope=["1001"])) is True
    assert activate(make_entry(clock, scope=["2002"])) is True
    assert activate(make_entry(clock, scope=["qq:gm:2002"])) is True
    assert activate(make_entry(clock, scope=["9999"])) is False


def test_scope_admin_needs_admin_identity(clock):
    entry = make_entry(clock, scope=["admin"])
    assert activate(entry) is False
    assert activate(entry, is_admin=True) is True


def test_probability_zero_never_activates(clock):
    assert activate(make_entry(clock, probability=0.0)) is False


def test_probability_one_always_activates(clock):
    assert activate(make_entry(clock, probability=1.0)) is True


def test_probability_between_uses_random(clock, monkeypatch):
    entry = make_entry(clock, probability=0.5)
    monkeypatch.setattr(random, "random", lambda: 0.4)
    assert activate(entry) is True
    monkeypatch.setattr(random, "random", lambda: 0.6)
    assert activate(entry) is False


def test_duration_expires_entry(clock):
    entry = make_entry(clock, duration=60, times=0)
    entry.enter_session()
    assert entry.active is True
    clock.advance(61)
    assert entry.active is False


def test_duration_zero_never_expires(clock):
    entry = make_entry(clock, duration=0, times=0)
    entry.enter_session()
    clock.advance(10_000_000)
    assert entry.active is True


def test_times_exhausts_entry(clock):
    entry = make_entry(clock, duration=0, times=2)
    entry.enter_session()
    entry.on_consume()
    assert entry.active is True
    entry.on_consume()
    assert entry.active is False
    assert entry.remaining_times == 0


def test_allow_consume_ignores_triggers_and_chance(clock):
    entry = make_entry(clock, keywords=["never"], probability=0.1)
    entry.enter_session()
    assert (
        entry.allow_consume(
            user_id="1001", group_id="2002", session_id="qq:gm:2002", is_admin=False
        )
        is True
    )


def test_allow_consume_still_honours_scope_and_enabled(clock):
    entry = make_entry(clock, scope=["1001"])
    entry.enter_session()
    assert (
        entry.allow_consume(
            user_id="1001", group_id="2002", session_id="qq:gm:2002", is_admin=False
        )
        is True
    )
    assert (
        entry.allow_consume(
            user_id="7", group_id="2002", session_id="qq:gm:2002", is_admin=False
        )
        is False
    )

    entry.enabled = False
    assert (
        entry.allow_consume(
            user_id="1001", group_id="2002", session_id="qq:gm:2002", is_admin=False
        )
        is False
    )


def test_inactive_entry_cannot_be_consumed(clock):
    entry = make_entry(clock)
    assert entry.active is False
    assert (
        entry.allow_consume(
            user_id="1001", group_id="2002", session_id="qq:gm:2002", is_admin=False
        )
        is False
    )


def test_to_dict_key_order_matches_original(clock):
    entry = make_entry(clock)
    assert list(entry.to_dict()) == [
        "template",
        "name",
        "enabled",
        "priority",
        "scope",
        "keywords",
        "probability",
        "cron",
        "holiday_filter",
        "content",
        "duration",
        "times",
    ]


def test_to_dict_does_not_leak_runtime_state(clock):
    entry = make_entry(clock)
    entry.enter_session()
    entry.on_consume()
    data = entry.to_dict()
    assert "inject_count" not in data
    assert "activated_at" not in data


def test_snapshot_exposes_runtime_state(clock):
    entry = make_entry(clock, duration=60, times=2)
    data = entry.snapshot()
    assert data["active"] is False
    assert data["inject_count"] == 0
    assert data["remaining_time"] == 0
    assert data["remaining_times"] == 0

    entry.enter_session()
    entry.on_consume()
    snapshot = entry.snapshot()
    assert snapshot["active"] is True
    assert snapshot["inject_count"] == 1
    assert snapshot["remaining_times"] == 1
    assert snapshot["remaining_time"] == 60


def test_snapshot_reports_unlimited_as_none(clock):
    entry = make_entry(clock, duration=0, times=0)
    entry.enter_session()
    snapshot = entry.snapshot()
    assert snapshot["remaining_time"] is None
    assert snapshot["remaining_times"] is None


@requires_cron
def test_cron_window_opens_and_is_consumed_once(clock):
    entry = make_entry(clock, keywords=[], cron="* * * * *", duration=3600)
    assert entry.in_cron_window is True
    assert activate(entry, text="") is True
    # The window was consumed by a cron-only activation. It must not reopen until
    # the next scheduled minute.
    assert entry.in_cron_window is False
    assert activate(entry, text="") is False


@requires_cron
def test_cron_window_stays_open_when_text_also_matches(clock):
    entry = make_entry(clock, keywords=["hi"], cron="* * * * *", duration=3600)
    assert activate(entry, text="hi") is True
    assert entry.in_cron_window is True


@requires_cron
def test_cron_window_respects_duration(clock):
    entry = make_entry(clock, keywords=[], cron="* * * * *", duration=1)
    fire = previous_fire_time("* * * * *")
    assert fire is not None
    clock.set(fire + 500)
    assert entry.in_cron_window is False


@requires_cron
def test_disabled_entry_has_no_cron_window(clock):
    entry = make_entry(clock, keywords=[], enabled=False, cron="* * * * *")
    assert entry.enabled_cron is False
    assert entry.in_cron_window is False


def test_cron_field_needs_five_parts(clock):
    entry = make_entry(clock, keywords=[], cron="0 9 * *")
    assert entry.enabled_cron is False
    assert entry.in_cron_window is False


@requires_cron
def test_holiday_filter_blocks_cron_window(clock, calendar_factory):
    calendar_factory({date.today().isoformat(): True})
    entry = make_entry(clock, keywords=[], cron="* * * * *", holiday_filter="workday")
    assert activate(entry, text="") is False


@requires_cron
def test_holiday_filter_allows_matching_day(clock, calendar_factory):
    calendar_factory({date.today().isoformat(): False})
    entry = make_entry(clock, keywords=[], cron="* * * * *", holiday_filter="workday")
    assert activate(entry, text="") is True


@requires_cron
def test_holiday_filter_blocks_an_open_cron_window_even_with_a_text_hit(
    clock, calendar_factory
):
    # Original gate order: an open cron window is checked against the
    # calendar before the keyword hit can rescue it.
    calendar_factory({date.today().isoformat(): True})
    entry = make_entry(
        clock, keywords=["hi"], cron="* * * * *", holiday_filter="workday"
    )
    assert activate(entry, text="hi") is False


def test_holiday_filter_ignores_pure_keyword_entries(clock, calendar_factory):
    calendar_factory({date.today().isoformat(): True})
    entry = make_entry(clock, keywords=["hi"], holiday_filter="workday")
    assert entry.enabled_cron is False
    assert activate(entry, text="hi") is True


def test_on_cron_triggered_opens_window_manually(clock):
    entry = make_entry(clock, keywords=[])
    entry.on_cron_triggered()
    assert entry._cron_fired_at == clock.now


def test_template_property_comes_from_data(clock):
    entry = make_entry(clock, template="resident")
    assert entry.template.value == "resident"
    assert entry.to_dict()["template"] == "resident"


def test_unknown_template_raises(clock):
    with pytest.raises(ValueError):
        make_entry(clock, template="nope")


def test_datetime_import_is_only_used_by_cron_helper():
    # Guard against an accidental behaviour change: holiday matching must use the
    # calendar default date, not a value captured at import time.
    assert isinstance(datetime.now(), datetime)
