"""The event budget excludes background, user and ordinary entries."""

from __future__ import annotations

import asyncio

import pytest
from conftest import FakeEvent, FakeMessage, FakeRequest
from core.prompt_manager import Prompt

SID = "qq:gm:2002"


def add(book, name, template="common", **fields):
    data = {
        "name": name,
        "content": name,
        "template": template,
        "keywords": ["hi"],
        "priority": 50,
        "probability": 1,
        "duration": 180,
        "times": 5,
        "cron": "",
    }
    if template in ("resident", "group", "user"):
        data.update(duration=0, times=0)
    data.update(fields)
    book.add_entries([data])
    return book.get(name)


def activate(engine, sid=SID, text="hi", user_id="1001", group_id="2002"):
    return engine.decide(
        session_id=sid, text=text, user_id=user_id, group_id=group_id, is_admin=False
    )


def consume(engine, sid=SID, user_id="1001", group_id="2002"):
    return engine.consume(session_id=sid, user_id=user_id, group_id=group_id)


def test_five_event_slots_are_one_schedule_and_four_random_entries(
    lorebook, engine, cfg, sessions
):
    cfg.max_inject_count = 5
    for index in range(8):
        add(lorebook, f"fixed-{index}", "resident", priority=100 + index)
    for index in range(3):
        add(lorebook, f"group-{index}", "group", priority=1, scope=["2002"])
    add(lorebook, "user", "user", scope=["1001"])
    for index in range(2):
        add(lorebook, f"normal-{index}")
    for index in range(5):
        add(lorebook, f"random-{index}", "chance", priority=index)
    add(lorebook, "day", "schedule", priority=90)
    activate(engine)
    sections = consume(engine)
    names = [section.name for section in sections]
    assert len(sections) == 19
    assert names[:11] == [f"fixed-{i}" for i in range(8)] + [
        f"group-{i}" for i in range(3)
    ]
    assert [name for name in names if name.startswith("random-")] == [
        f"random-{i}" for i in range(4)
    ]
    assert names[-1] == "day"
    by_name = {entry.name: entry for entry in sessions.get_sorted_active(SID)}
    assert by_name["random-4"]._inject_count == 0
    assert by_name["random-4"].active is True


@pytest.mark.parametrize("has_schedule", [False, True])
def test_one_event_slot_never_hides_free_information(
    lorebook, engine, cfg, has_schedule
):
    cfg.max_inject_count = 1
    add(lorebook, "fixed", "resident")
    add(lorebook, "group", "group", scope=["2002"])
    add(lorebook, "user", "user", scope=["1001"])
    add(lorebook, "normal")
    add(lorebook, "random", "chance")
    if has_schedule:
        add(lorebook, "day", "schedule")
    activate(engine)
    names = [section.name for section in consume(engine)]
    assert names[:4] == ["fixed", "group", "user", "normal"]
    assert names[4:] == (["day"] if has_schedule else ["random"])


def test_zero_event_limit_is_unlimited_but_schedule_slot_is_single(
    lorebook, engine, cfg
):
    cfg.max_inject_count = 0
    for index in range(7):
        add(lorebook, f"random-{index}", "chance")
    add(lorebook, "day-a", "schedule", priority=80)
    add(lorebook, "day-b", "schedule", priority=90)
    activate(engine)
    sections = consume(engine)
    assert len(sections) == 8
    assert [section.name for section in sections if section.schedule] == ["day-a"]


def test_fixed_ignore_priority_and_other_kinds_do_not_replace_each_other(
    lorebook, engine, cfg
):
    cfg.allow_same_priority = False
    cfg.max_inject_count = 1
    add(lorebook, "z", "resident", priority=1)
    add(lorebook, "a", "resident", priority=999)
    add(lorebook, "b", "resident", priority=1)
    add(lorebook, "group", "group", priority=1, scope=["2002"])
    add(lorebook, "user", "user", priority=1, scope=["1001"])
    add(lorebook, "normal", priority=1)
    add(lorebook, "random", "chance", priority=1)
    activate(engine)
    assert [section.name for section in consume(engine)] == [
        "a",
        "b",
        "z",
        "group",
        "user",
        "normal",
        "random",
    ]


@pytest.mark.parametrize(
    "template,duration,times,probability,kind",
    [
        ("resident", 180, 5, 0.5, "fixed"),
        ("common", 0, 0, 1, "fixed"),
        ("default", 0, 0, 0.5, "random"),
        ("chance", 0, 0, 1, "random"),
        ("group", 0, 0, 0.5, "group"),
        ("user", 0, 0, 0.5, "user"),
        ("schedule", 180, 5, 0.5, "schedule"),
        ("common", 180, 5, 1, "normal"),
    ],
)
def test_entry_kinds_preserve_explicit_background_and_user_templates(
    lorebook, template, duration, times, probability, kind
):
    entry = add(
        lorebook,
        "entry",
        template,
        duration=duration,
        times=times,
        probability=probability,
    )
    assert entry.kind == kind
    assert entry.snapshot()["priority_active"] is (kind != "fixed")


def test_probability_entry_without_chance_template_uses_random_budget(
    lorebook, engine, cfg, monkeypatch
):
    from kira_plugin_worldbook.core import entry as entry_module

    monkeypatch.setattr(entry_module.random, "random", lambda: 0)
    cfg.max_inject_count = 1
    add(lorebook, "legacy", duration=0, times=0)
    add(lorebook, "normal")
    add(lorebook, "user", "user", scope=["1001"], probability=0.5)
    add(lorebook, "random", "default", duration=0, times=0, probability=0.5)
    add(lorebook, "day", "schedule")
    activate(engine)
    sections = consume(engine)
    assert [section.name for section in sections] == ["legacy", "user", "normal", "day"]
    assert all(section.name != "random" for section in sections)


def test_fixed_priority_does_not_reserve_new_event_default_priority(lorebook):
    add(lorebook, "fixed", "resident", priority=31)
    add(lorebook, "existing", "chance", priority=32)
    lorebook.add_entries(
        [{"name": "new", "content": "new", "template": "chance", "probability": 1}]
    )
    assert lorebook.get("new").priority == 31


def test_fixed_priority_does_not_reserve_import_batch_priority(lorebook):
    lorebook.add_entries(
        [
            {
                "name": "fixed",
                "content": "fixed",
                "template": "resident",
                "priority": 31,
            },
            {
                "name": "random",
                "content": "random",
                "template": "chance",
                "probability": 1,
            },
        ]
    )
    assert lorebook.get("random").priority == 31


def test_unused_fixed_priority_edit_does_not_clear_active_snapshot(plugin):
    add(plugin.lorebook, "fixed", "resident", priority=1)
    event = FakeEvent("hi")
    request = FakeRequest()
    request.system_prompt = [Prompt("role", name="role"), Prompt("time", name="time")]
    asyncio.run(plugin.on_llm_request(event, request))
    original = plugin.sessions.get_sorted_active(SID)[0]
    first = next(
        p.content for p in request.system_prompt if p.name == "worldbook_system"
    )
    asyncio.run(plugin.api_update_entry("fixed", {"priority": 999}))
    assert plugin.lorebook.get("fixed").priority == 999
    assert plugin.sessions.get_sorted_active(SID)[0] is original
    notice = FakeEvent("", message=FakeMessage(user_id="unknown", group_id=None))
    second = FakeRequest()
    second.system_prompt = [Prompt("role", name="role"), Prompt("time", name="time")]
    asyncio.run(plugin.on_llm_request(notice, second))
    assert (
        next(p.content for p in second.system_prompt if p.name == "worldbook_system")
        == first
    )


def test_group_information_follows_fixed_only_in_its_session(lorebook, engine):
    add(lorebook, "fixed", "resident", priority=999)
    add(lorebook, "group", "group", priority=1, scope=["2002"])
    activate(engine)
    first = consume(engine)
    assert [section.name for section in first] == ["fixed", "group"]
    assert consume(engine, user_id="unknown", group_id="") == first
    activate(engine, sid="qq:gm:3003", group_id="3003")
    assert [
        section.name for section in consume(engine, sid="qq:gm:3003", group_id="3003")
    ] == ["fixed"]


@pytest.mark.parametrize("template,scope", [("schedule", ["1001"]), ("common", [])])
def test_cron_qualification_is_independent_for_dynamic_entries(
    lorebook, engine, clock, monkeypatch, template, scope
):
    from kira_plugin_worldbook.core import entry as entry_module

    monkeypatch.setattr(
        entry_module, "previous_fire_time", lambda expression: clock.now
    )
    add(lorebook, "cron", template, keywords=[], cron="* * * * *", scope=scope)
    activate(engine, text="")
    first = consume(engine)
    assert [section.name for section in first] == ["cron"]
    assert first[0].system is False
    activate(engine, sid="qq:gm:3003", text="", group_id="3003")
    assert [
        section.name for section in consume(engine, sid="qq:gm:3003", group_id="3003")
    ] == ["cron"]
