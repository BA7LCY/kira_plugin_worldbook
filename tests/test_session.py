"""SessionCache: merging rules and the "refresh every entry" behaviour."""

from __future__ import annotations

from kira_plugin_worldbook.core.config import PluginConfig
from kira_plugin_worldbook.core.entry import LoreEntry
from kira_plugin_worldbook.core.session import SessionCache

SID = "qq:gm:2002"


def make_entry(clock=None, **overrides) -> LoreEntry:
    data = {
        "name": "a",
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


def test_attach_stores_a_deep_copy(clock, sessions):
    entry = make_entry(clock, name="a")
    sessions.attach(SID, [entry])
    sessions.get_sorted_active(SID)[0].on_consume()
    assert entry._inject_count == 0


def test_attach_replaces_same_name(clock, sessions):
    sessions.attach(SID, [make_entry(clock, name="a", priority=10)])
    sessions.attach(SID, [make_entry(clock, name="a", priority=90)])
    active = sessions.get_sorted_active(SID)
    assert [e.name for e in active] == ["a"]
    assert active[0].priority == 90


def test_attach_keeps_both_when_priorities_differ(clock, sessions):
    sessions.attach(SID, [make_entry(clock, name="a", priority=10)])
    sessions.attach(SID, [make_entry(clock, name="b", priority=20)])
    assert [e.name for e in sessions.get_sorted_active(SID)] == ["a", "b"]


def test_same_priority_entries_coexist_by_default(clock, sessions):
    sessions.attach(SID, [make_entry(clock, name="a", priority=50)])
    sessions.attach(SID, [make_entry(clock, name="b", priority=50)])
    assert [e.name for e in sessions.get_sorted_active(SID)] == ["a", "b"]


def test_same_priority_entries_replace_when_disabled(clock, cfg):
    cfg.allow_same_priority = False
    cache = SessionCache(cfg)
    cache.attach(SID, [make_entry(clock, name="a", priority=50)])
    cache.attach(SID, [make_entry(clock, name="b", priority=50)])
    assert [e.name for e in cache.get_sorted_active(SID)] == ["b"]


def test_attach_refreshes_every_surviving_entry(clock, sessions):
    sessions.attach(SID, [make_entry(clock, name="a")])
    clock.advance(120)
    sessions.attach(SID, [make_entry(clock, name="b")])
    active = {e.name: e for e in sessions.get_sorted_active(SID)}
    assert active["a"]._activated_at == clock.now
    assert active["b"]._activated_at == clock.now


def test_get_sorted_active_orders_by_priority(clock, sessions):
    sessions.attach(
        SID,
        [
            make_entry(clock, name="late", priority=80),
            make_entry(clock, name="early", priority=10),
            make_entry(clock, name="middle", priority=50),
        ],
    )
    assert [e.name for e in sessions.get_sorted_active(SID)] == [
        "early",
        "middle",
        "late",
    ]


def test_expired_entries_are_dropped_and_session_cleared(clock, sessions):
    sessions.attach(SID, [make_entry(clock, name="a", duration=10)])
    clock.advance(11)
    assert sessions.get_sorted_active(SID) == []
    assert sessions.snapshot() == []


def test_remove_returns_removed_names(clock, sessions):
    sessions.attach(SID, [make_entry(clock, name="a"), make_entry(clock, name="b")])
    assert sessions.remove(SID, ["a", "missing"]) == ["a"]
    assert [e.name for e in sessions.get_sorted_active(SID)] == ["b"]


def test_clear_and_clear_all(clock, sessions):
    sessions.attach(SID, [make_entry(clock, name="a")])
    sessions.attach("qq:dm:1001", [make_entry(clock, name="b")])

    assert sessions.clear(SID) is True
    assert sessions.clear(SID) is False
    assert [item["session_id"] for item in sessions.snapshot()] == ["qq:dm:1001"]

    sessions.clear_all()
    assert sessions.snapshot() == []


def test_snapshot_is_sorted_by_session_id(clock, sessions):
    sessions.attach("qq:gm:3003", [make_entry(clock, name="a")])
    sessions.attach("qq:dm:1001", [make_entry(clock, name="a")])
    assert [item["session_id"] for item in sessions.snapshot()] == [
        "qq:dm:1001",
        "qq:gm:3003",
    ]


def test_allow_same_priority_reads_config(data_dir, plugin_dir):
    cfg = PluginConfig(
        {"allow_same_priority": "false"}, data_dir=data_dir, plugin_dir=plugin_dir
    )
    assert cfg.allow_same_priority is False

    cfg = PluginConfig(
        {"allow_same_priority": True}, data_dir=data_dir, plugin_dir=plugin_dir
    )
    assert cfg.allow_same_priority is True
