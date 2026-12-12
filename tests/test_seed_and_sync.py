"""Seed normalisation and catalog/session synchronisation."""

from __future__ import annotations

import asyncio
import json

from conftest import FakeEvent, FakeRequest
from kira_plugin_worldbook.core.engine import WorldbookEngine
from kira_plugin_worldbook.core.lorebook import Lorebook
from kira_plugin_worldbook.core.session import SessionCache
from kira_plugin_worldbook.core.store import EntryStore
from kira_plugin_worldbook.core.wildcard import create_resolver

SID = "qq:gm:2002"


def write_seed(path, entries):
    path.write_text(
        json.dumps({"entries": entries}, ensure_ascii=False), encoding="utf-8"
    )
    return path


def make_book(cfg, seed_path, clock):
    store = EntryStore(cfg.entries_path, default_lorefile=seed_path)
    book = Lorebook(cfg, store, clock=clock)
    book.initialize()
    return book


def test_bundled_style_seed_entries_get_template_defaults(cfg, tmp_path, clock):
    seed = write_seed(
        tmp_path / "seed.json",
        [
            {"name": "plain", "content": "a", "keywords": ["hi"]},
            {"name": "resident", "content": "b", "template": "resident"},
        ],
    )

    book = make_book(cfg, seed, clock)

    plain = book.get("plain")
    assert plain.priority == 51  # common base 50, first free slot
    assert plain.holiday_filter == "ignore"
    assert plain.enabled is True
    assert plain.duration == 180
    assert plain.times == 5
    assert plain.scope == []

    resident = book.get("resident")
    assert resident.priority == 11
    assert resident.keywords == [".*"]
    assert resident.duration == 0

    saved = json.loads(cfg.entries_path.read_text(encoding="utf-8"))
    assert [item["name"] for item in saved["entries"]] == ["resident", "plain"]
    for item in saved["entries"]:
        assert isinstance(item["priority"], int)
        assert item["holiday_filter"] == "ignore"


def test_malformed_seed_entries_are_skipped(cfg, tmp_path, clock):
    seed = write_seed(
        tmp_path / "seed.json",
        [
            {"name": "ok", "content": "fine"},
            {"name": "no-content"},
            {"content": "no name"},
            {"name": "bad-type", "content": "x", "duration": "soon"},
        ],
    )

    book = make_book(cfg, seed, clock)

    assert [e.name for e in book.entries] == ["ok"]


def test_import_batch_assigns_distinct_free_priorities(lorebook):
    lorebook.add_entries([{"name": "taken", "content": "x", "priority": 51}])
    added = lorebook.add_entries(
        [{"name": "one", "content": "a"}, {"name": "two", "content": "b"}]
    )
    assert added == ["one", "two"]
    assert lorebook.get("one").priority == 52
    assert lorebook.get("two").priority == 53


def test_disabled_catalog_entry_stops_live_injection(lorebook, engine, sessions):
    lorebook.add_entries([{"name": "greet", "content": "hello", "keywords": ["hi"]}])
    engine.decide(
        session_id=SID, text="hi", user_id="1001", group_id="2002", is_admin=False
    )
    assert sessions.get_sorted_active(SID)

    lorebook.get("greet").enabled = False

    assert engine.consume(session_id=SID, user_id="1001", group_id="2002") == []
    assert sessions.get_sorted_active(SID) == []


def test_api_update_clears_the_session_snapshot(plugin):
    plugin.lorebook.add_entries(
        [
            {
                "name": "greet",
                "content": "hello",
                "keywords": ["hi"],
                "duration": 0,
                "times": 0,
            }
        ]
    )
    asyncio.run(plugin.on_llm_request(FakeEvent("hi"), FakeRequest()))
    assert plugin.sessions.get_sorted_active("qq:gm:2002")

    asyncio.run(
        plugin.api_update_entry("greet", {"content": "updated", "enabled": False})
    )

    assert plugin.sessions.get_sorted_active("qq:gm:2002") == []
    assert asyncio.run(plugin.api_sessions())["sessions"] == []


def test_api_rename_clears_the_old_session_snapshot(plugin):
    plugin.lorebook.add_entries(
        [
            {
                "name": "greet",
                "content": "hello",
                "keywords": ["hi"],
                "duration": 0,
                "times": 0,
            }
        ]
    )
    asyncio.run(plugin.on_llm_request(FakeEvent("hi"), FakeRequest()))

    result = asyncio.run(plugin.api_update_entry("greet", {"name": "hello"}))

    assert result["entry"]["name"] == "hello"
    assert plugin.sessions.get_sorted_active("qq:gm:2002") == []


def test_session_purge_drops_only_the_named_entries(clock, sessions, cfg):
    from kira_plugin_worldbook.core.entry import LoreEntry

    def entry(name):
        return LoreEntry(
            {
                "name": name,
                "enabled": True,
                "priority": 50,
                "scope": [],
                "keywords": ["hi"],
                "probability": 1.0,
                "cron": "",
                "holiday_filter": "ignore",
                "content": "x",
                "duration": 0,
                "times": 0,
            },
            clock=clock,
        )

    sessions.attach("qq:gm:1", [entry("a"), entry("b")])
    sessions.attach("qq:dm:2", [entry("a")])

    sessions.purge(["a"])

    assert [e.name for e in sessions.get_sorted_active("qq:gm:1")] == ["b"]
    assert sessions.get_sorted_active("qq:dm:2") == []


def test_engine_and_resolver_are_wired(cfg, lorebook, sessions):
    engine = WorldbookEngine(cfg, lorebook, SessionCache(cfg), create_resolver())
    assert engine.build_block([]) == ""
    assert engine.build_block(["## [a]\nx"]) == "\n\n## [a]\nx\n\n"
