"""Lorebook: template defaults, priority resolution and persistence."""

from __future__ import annotations

import json

import pytest
from kira_plugin_worldbook.core.lorebook import Lorebook
from kira_plugin_worldbook.core.store import EntryStore


def test_add_entries_applies_template_defaults(lorebook):
    assert lorebook.add_entries(
        [{"name": "res", "content": "stay", "template": "resident"}]
    ) == ["res"]

    entry = lorebook.get("res")
    assert entry.priority == 11  # resident base is 10, first free slot is 11
    assert entry.keywords == [".*"]
    assert entry.duration == 0
    assert entry.times == 0
    assert entry.enabled is True


def test_explicit_priority_wins(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x", "priority": 7}])
    assert lorebook.get("a").priority == 7


def test_priority_skips_used_slots(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x", "priority": 51}])
    lorebook.add_entries([{"name": "b", "content": "y"}])
    assert lorebook.get("b").priority == 52


def test_add_requires_name_and_content(lorebook):
    with pytest.raises(ValueError):
        lorebook.add_entries([{"name": "a"}])
    with pytest.raises(ValueError):
        lorebook.add_entries([{"content": "b"}])


def test_duplicate_names_are_skipped_by_default(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}])
    assert lorebook.add_entries([{"name": "a", "content": "y"}]) == []
    assert lorebook.get("a").content == "x"


def test_duplicate_names_raise_when_strict(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}])
    with pytest.raises(ValueError):
        lorebook.add_entries([{"name": "a", "content": "y"}], skip_existing=False)


def test_unknown_template_raises(lorebook):
    with pytest.raises(ValueError):
        lorebook.add_entries([{"name": "a", "content": "x", "template": "mystery"}])


def test_imported_holiday_filter_is_kept(lorebook):
    lorebook.add_entries(
        [{"name": "work", "content": "x", "holiday_filter": "workday"}]
    )
    assert lorebook.get("work").holiday_filter == "workday"


def test_entries_without_holiday_filter_default_to_ignore(lorebook):
    lorebook.add_entries([{"name": "free", "content": "x"}])
    assert lorebook.get("free").holiday_filter == "ignore"


def test_update_entry_renames_and_keeps_the_object(lorebook):
    lorebook.add_entries([{"name": "old", "content": "x"}])
    entry = lorebook.update_entry("old", {"name": "new", "content": "y"})
    assert entry.name == "new"
    assert lorebook.get("old") is None
    assert lorebook.get("new").content == "y"


def test_update_entry_rejects_duplicate_rename(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}, {"name": "b", "content": "y"}])
    with pytest.raises(ValueError):
        lorebook.update_entry("b", {"name": "a"})


def test_update_entry_unknown_name_raises(lorebook):
    with pytest.raises(KeyError):
        lorebook.update_entry("missing", {"content": "x"})


def test_update_entry_clamps_probability(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}])
    lorebook.update_entry("a", {"probability": 5})
    assert lorebook.get("a").probability == 1.0
    lorebook.update_entry("a", {"probability": -2})
    assert lorebook.get("a").probability == 0.0


def test_update_entry_rejects_unknown_holiday_filter(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}])
    lorebook.update_entry("a", {"holiday_filter": "festival"})
    assert lorebook.get("a").holiday_filter == "ignore"


def test_update_entry_recompiles_keywords(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x", "keywords": ["old"]}])
    entry = lorebook.update_entry("a", {"keywords": ["new"]})
    assert (
        entry.check_activate(
            text="new", user_id="", group_id="", session_id="", is_admin=False
        )
        is True
    )
    assert (
        entry.check_activate(
            text="old", user_id="", group_id="", session_id="", is_admin=False
        )
        is False
    )


def test_remove_entries_reports_missing(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}])
    removed, missing = lorebook.remove_entries(["a", "b"])
    assert removed == ["a"]
    assert missing == ["b"]
    assert len(lorebook) == 0


def test_entries_are_persisted_in_priority_order(lorebook, cfg):
    lorebook.add_entries(
        [
            {"name": "late", "content": "x", "priority": 90},
            {"name": "early", "content": "y", "priority": 5},
        ]
    )

    payload = json.loads(cfg.entries_path.read_text(encoding="utf-8"))
    assert [item["name"] for item in payload["entries"]] == ["early", "late"]


def test_a_new_lorebook_reloads_persisted_entries(cfg, store, clock):
    first = Lorebook(cfg, store, clock=clock)
    first.initialize()
    first.add_entries([{"name": "kept", "content": "body", "keywords": ["k"]}])

    second = Lorebook(cfg, EntryStore(cfg.entries_path), clock=clock)
    second.initialize()
    assert second.get("kept").content == "body"
    assert second.get("kept").keywords == ["k"]


def test_initialize_skips_entries_without_name_or_content(store, cfg, clock):
    store.save([{"name": "", "content": "x"}, {"name": "ok", "content": "y"}])
    book = Lorebook(cfg, store, clock=clock)
    book.initialize()
    assert [e.name for e in book.entries] == ["ok"]


def test_initialize_does_not_overwrite_duplicates(store, cfg, clock):
    store.save(
        [
            {"name": "dup", "content": "first"},
            {"name": "dup", "content": "second"},
        ]
    )
    book = Lorebook(cfg, store, clock=clock)
    book.initialize()
    assert book.get("dup").content == "first"


def test_export_entries_filters_by_name(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}, {"name": "b", "content": "y"}])
    assert [e.name for e in lorebook.export_entries(["b"])] == ["b"]
    assert [e.name for e in lorebook.export_entries()] == ["a", "b"]


def test_snapshot_exposes_cron_state(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x", "cron": "0 9 * * *"}])
    snapshot = lorebook.snapshot()[0]
    assert snapshot["enabled_cron"] is True
    assert "cron_window_open" in snapshot
