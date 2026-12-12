"""EntryStore: atomic writes and seeding from the bundled default book."""

from __future__ import annotations

import json

from kira_plugin_worldbook.core.store import EntryStore


def test_load_returns_empty_without_file_or_default(cfg):
    store = EntryStore(cfg.entries_path)
    assert store.load() == []


def test_save_then_load_round_trip(cfg):
    store = EntryStore(cfg.entries_path)
    store.save([{"name": "a", "content": "x"}])
    assert store.load() == [{"name": "a", "content": "x"}]


def test_save_leaves_no_temporary_files(cfg):
    store = EntryStore(cfg.entries_path)
    store.save([{"name": "a", "content": "x"}])
    leftovers = [p.name for p in cfg.data_dir.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_saved_file_is_wrapped_in_an_entries_key(cfg):
    store = EntryStore(cfg.entries_path)
    store.save([{"name": "a", "content": "x"}])
    payload = json.loads(cfg.entries_path.read_text(encoding="utf-8"))
    assert list(payload) == ["entries"]


def test_load_accepts_a_bare_list(cfg):
    cfg.entries_path.write_text('[{"name": "a", "content": "x"}]', encoding="utf-8")
    assert EntryStore(cfg.entries_path).load() == [{"name": "a", "content": "x"}]


def test_broken_json_is_reported_as_empty(cfg):
    cfg.entries_path.write_text("{not json", encoding="utf-8")
    assert EntryStore(cfg.entries_path).load() == []


def test_non_list_payload_is_reported_as_empty(cfg):
    cfg.entries_path.write_text('{"entries": "nope"}', encoding="utf-8")
    assert EntryStore(cfg.entries_path).load() == []


def test_first_load_seeds_from_the_bundled_book(cfg, plugin_dir):
    store = EntryStore(
        cfg.entries_path, default_lorefile=plugin_dir / "default_lorebook.yaml"
    )
    items = store.load()
    assert len(items) > 0
    assert cfg.entries_path.exists()

    # The seed is written once: a second load must read the file, not the default.
    items_again = store.load()
    assert items_again == items


def test_seed_is_skipped_when_default_is_missing(cfg, tmp_path):
    store = EntryStore(cfg.entries_path, default_lorefile=tmp_path / "missing.yaml")
    assert store.load() == []
