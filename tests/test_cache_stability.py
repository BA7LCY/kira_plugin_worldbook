"""Regression coverage for stable scopes, reserved budgets and schedule handoff."""

from __future__ import annotations

import asyncio

import pytest
from conftest import FakeEvent, FakeMessage, FakeRequest
from core.prompt_manager import Prompt

SID = "qq:gm:2002"


def add(lorebook, name, **overrides):
    payload = {
        "name": name,
        "content": f"content of {name}",
        "keywords": ["hi"],
        "priority": 50,
        "template": "common",
    }
    payload.update(overrides)
    lorebook.add_entries([payload])
    return lorebook.get(name)


def activate(engine, text="hi", *, sid=SID, user_id="1001", group_id="2002"):
    return engine.decide(
        session_id=sid,
        text=text,
        user_id=user_id,
        group_id=group_id,
        is_admin=False,
    )


def consume(engine, *, sid=SID, user_id="1001", group_id="2002"):
    return engine.consume(
        session_id=sid,
        user_id=user_id,
        group_id=group_id,
        user_name=f"name-{user_id}",
    )


def names(sections):
    return [section.name for section in sections]


def test_permanent_user_scope_is_dynamic(lorebook, engine):
    add(lorebook, "personal", template="user", scope=["1001"], duration=0, times=0)
    activate(engine)
    sections = consume(engine)
    assert [(s.name, s.system, s.schedule) for s in sections] == [
        ("personal", False, False)
    ]


def test_schedule_does_not_expire_or_exhaust(lorebook, engine, clock):
    add(lorebook, "day", template="schedule", cron="", duration=1, times=1)
    activate(engine)
    first = consume(engine)
    clock.advance(2)
    second = consume(engine)
    assert names(first) == ["day"]
    assert second == first


def test_schedule_uses_one_event_slot_without_counting_fixed(lorebook, engine, cfg):
    cfg.max_inject_count = 1
    add(lorebook, "resident", template="resident", priority=10, duration=0, times=0)
    add(lorebook, "day", template="schedule", priority=90, cron="")
    activate(engine)
    assert names(consume(engine)) == ["resident", "day"]


def test_fixed_entries_do_not_spend_the_random_event_budget(lorebook, engine, cfg):
    cfg.max_inject_count = 1
    add(lorebook, "resident", template="resident", priority=100, duration=0, times=0)
    add(
        lorebook,
        "dynamic",
        template="chance",
        probability=1,
        priority=1,
        duration=180,
        times=5,
    )
    activate(engine)
    assert names(consume(engine)) == ["resident", "dynamic"]


@pytest.mark.parametrize(
    "template", ["common", "resident", "group", "chance", "schedule"]
)
def test_personal_scope_is_dynamic_for_every_template(lorebook, engine, template):
    add(
        lorebook,
        "personal",
        template=template,
        scope=["1001"],
        duration=0,
        times=0,
        probability=1,
        cron="",
        content="who={user}",
    )
    activate(engine)
    sections = consume(engine)
    assert len(sections) == 1
    assert sections[0].system is False
    assert sections[0].schedule is False
    assert "name-1001(1001)" in sections[0].text
    assert consume(engine, user_id="unknown") == []


@pytest.mark.parametrize("scope", [["2002"], [SID], ["2002", "1001"]])
def test_fixed_session_scope_stays_stable_for_notice(lorebook, engine, scope):
    add(
        lorebook,
        "fixed",
        scope=scope,
        duration=0,
        times=0,
        content="who={user} where={group_id}",
    )
    activate(engine)
    first = consume(engine)
    second = consume(engine, user_id="unknown", group_id="")
    assert second == first
    assert first[0].system is True
    assert "who=当前用户" in first[0].text
    assert "where=2002" in first[0].text


def test_admin_scope_stays_dynamic(lorebook, engine):
    add(
        lorebook,
        "admin-only",
        template="resident",
        scope=["admin"],
        duration=0,
        times=0,
    )
    engine.decide(
        session_id="webchat:dm:admin",
        text="hi",
        user_id="admin",
        group_id="",
        is_admin=True,
    )
    sections = engine.consume(
        session_id="webchat:dm:admin", user_id="admin", group_id="", is_admin=True
    )
    assert [(s.system, s.schedule) for s in sections] == [(False, False)]


def test_private_session_id_does_not_supply_a_missing_user(lorebook, engine):
    sid = "qq:dm:1001"
    add(lorebook, "personal", template="user", scope=["1001"], duration=0, times=0)
    activate(engine, sid=sid, group_id="")
    assert names(consume(engine, sid=sid, group_id="")) == ["personal"]
    assert consume(engine, sid=sid, group_id="", user_id="unknown") == []


def run_hook(plugin, text, *, user_id="1001", group_id="2002"):
    event = FakeEvent(text, message=FakeMessage(user_id=user_id, group_id=group_id))
    event.messages[0].is_notice = user_id == "unknown"
    request = FakeRequest()
    request.system_prompt = [
        Prompt("fixed role", name="role"),
        Prompt("framework time", name="time"),
    ]
    asyncio.run(plugin.on_llm_request(event, request))
    return request


def block(request, name):
    return "\n".join(str(p.content) for p in request.system_prompt if p.name == name)


@pytest.mark.parametrize("sender", ["unknown", "system_proactive"])
def test_notice_hook_keeps_static_blocks_and_filters_personal_entry(plugin, sender):
    add(
        plugin.lorebook,
        "fixed",
        template="resident",
        scope=["2002"],
        duration=0,
        times=0,
        priority=10,
    )
    add(
        plugin.lorebook,
        "personal",
        template="user",
        scope=["1001"],
        duration=0,
        times=0,
        priority=5,
    )
    add(
        plugin.lorebook,
        "day",
        template="schedule",
        scope=["2002"],
        cron="",
        content="day {time} {group_id}",
        priority=90,
    )
    first = run_hook(plugin, "hi")
    notice = run_hook(plugin, "", user_id=sender, group_id=None)
    for request in (first, notice):
        assert [p.name for p in request.system_prompt[:4]] == [
            "role",
            "worldbook_system",
            "worldbook_schedule",
            "time",
        ]
        assert all(p.name == "time" for p in request.system_prompt[4:])
        assert block(request, "worldbook_schedule")
        assert "personal" not in block(request, "worldbook_system")
        assert all(
            p.persist is False
            for p in request.system_prompt
            if p.name.startswith("worldbook_")
        )
    for name in ("worldbook_system", "worldbook_schedule"):
        assert block(first, name).encode("utf-8") == block(notice, name).encode("utf-8")
    assert [
        (p.name, str(p.content)) for p in first.system_prompt if p.name != "time"
    ] == [(p.name, str(p.content)) for p in notice.system_prompt if p.name != "time"]
    assert "## [personal]" in block(first, "time")
    assert "## [personal]" not in block(notice, "time")


def test_new_qualified_schedule_replaces_retained_schedule(lorebook, engine, clock):
    add(
        lorebook,
        "work",
        template="schedule",
        keywords=["work"],
        cron="",
        duration=1,
        times=1,
    )
    add(
        lorebook, "rest", template="schedule", keywords=["rest"], cron="", enabled=False
    )
    activate(engine, "work")
    first = consume(engine)
    clock.advance(86400)
    activate(engine, "rest")
    assert consume(engine) == first
    lorebook.get("rest").enabled = True
    activate(engine, "rest")
    assert names(consume(engine)) == ["rest"]


def test_rejected_probability_does_not_remove_current_schedule(lorebook, engine):
    add(lorebook, "work", template="schedule", keywords=["work"], cron="")
    add(
        lorebook,
        "rejected",
        template="schedule",
        keywords=["next"],
        cron="",
        probability=0,
    )
    activate(engine, "work")
    first = consume(engine)
    assert activate(engine, "next") == []
    assert consume(engine) == first


def test_rejected_holiday_does_not_remove_current_schedule(
    lorebook, engine, clock, monkeypatch
):
    from kira_plugin_worldbook.core import entry as entry_module

    monkeypatch.setattr(
        entry_module, "previous_fire_time", lambda expression: clock.now
    )
    add(lorebook, "work", template="schedule", keywords=["work"], cron="")
    activate(engine, "work")
    first = consume(engine)
    rejected = add(
        lorebook,
        "rejected",
        template="schedule",
        keywords=[],
        cron="* * * * *",
        holiday_filter="holiday",
    )
    monkeypatch.setattr(rejected, "_calendar_match", lambda: False)
    assert activate(engine, "") == []
    assert consume(engine) == first


def test_same_schedule_retrigger_reuses_frozen_text(lorebook, engine, sessions, clock):
    calls = []
    engine.resolver.register(
        "changing", lambda view: calls.append(view.user_id) or len(calls)
    )
    add(
        lorebook,
        "day",
        template="schedule",
        cron="",
        duration=1,
        times=1,
        content="value={changing} user={user} group={group_id}",
    )
    activate(engine)
    first = consume(engine)
    current = sessions.get_sorted_active(SID)[0]
    activated_at = current._activated_at
    clock.advance(3600)
    activate(engine)
    assert consume(engine, user_id="unknown", group_id="") == first
    assert sessions.get_sorted_active(SID)[0] is current
    assert current._activated_at == activated_at
    assert calls == ["1001"]


def test_new_schedule_candidates_use_priority_then_fixed_name(
    lorebook, engine, sessions
):
    add(lorebook, "b", template="schedule", priority=5, cron="")
    add(lorebook, "a", template="schedule", priority=5, cron="")
    add(lorebook, "early-name", template="schedule", priority=10, cron="")
    activate(engine)
    assert names(consume(engine)) == ["a"]
    current = sessions.get_sorted_active(SID)[0]
    activate(engine)
    assert names(consume(engine)) == ["a"]
    assert sessions.get_sorted_active(SID)[0] is current


def test_schedule_and_regular_priority_collisions_are_independent(
    lorebook, engine, cfg
):
    cfg.allow_same_priority = False
    add(lorebook, "resident", template="resident", priority=10, duration=0, times=0)
    add(lorebook, "dynamic", priority=10, duration=180, times=5)
    add(lorebook, "day", template="schedule", priority=10, cron="")
    activate(engine)
    assert names(consume(engine)) == ["resident", "dynamic", "day"]


def test_five_non_schedule_entries_can_coexist_with_schedule(
    lorebook, engine, cfg, clock
):
    cfg.max_inject_count = 5
    for name in ("base-a", "base-b", "base-c"):
        add(lorebook, name, template="resident", priority=10, duration=0, times=0)
    add(lorebook, "style", priority=20, duration=60, times=0)
    add(
        lorebook,
        "personal",
        template="user",
        scope=["1001"],
        priority=25,
        duration=0,
        times=0,
    )
    add(lorebook, "day", template="schedule", priority=90, cron="")
    activate(engine)
    first = consume(engine)
    assert len(first) == 6
    fixed = [s for s in first if s.system]
    clock.advance(61)
    activate(engine, "", user_id="unknown")
    notice = consume(engine, user_id="unknown")
    assert [s for s in notice if s.system] == fixed
    assert names(notice) == ["base-a", "base-b", "base-c", "day"]


def test_unlimited_budget_still_has_only_one_schedule(lorebook, engine, cfg):
    cfg.max_inject_count = 0
    for index in range(8):
        add(lorebook, f"regular-{index}", priority=index)
    add(lorebook, "day-a", template="schedule", priority=90, cron="")
    add(lorebook, "day-b", template="schedule", priority=91, cron="")
    activate(engine)
    sections = consume(engine)
    assert len(sections) == 9
    assert [s.name for s in sections if s.schedule] == ["day-a"]


def test_personal_schedule_uses_dynamic_budget_not_schedule_slot(lorebook, engine, cfg):
    cfg.max_inject_count = 1
    add(lorebook, "resident", template="resident", duration=0, times=0, priority=10)
    add(
        lorebook,
        "personal-day",
        template="schedule",
        scope=["1001"],
        cron="",
        priority=1,
    )
    add(lorebook, "global-day", template="schedule", cron="", priority=90)
    activate(engine)
    assert names(consume(engine)) == ["resident", "global-day"]
    cfg.max_inject_count = 2
    sections = consume(engine)
    assert names(sections) == ["resident", "personal-day", "global-day"]
    personal = next(s for s in sections if s.name == "personal-day")
    assert (personal.system, personal.schedule) == (False, False)


def test_live_scope_edit_cannot_keep_old_permission(lorebook, engine):
    personal = add(
        lorebook, "personal", template="user", scope=["1001"], duration=0, times=0
    )
    activate(engine)
    assert names(consume(engine)) == ["personal"]
    personal.scope = ["other-user"]
    assert consume(engine) == []


def test_schedule_scope_edit_invalidates_stable_slot(lorebook, engine, sessions):
    day = add(lorebook, "day", template="schedule", cron="")
    activate(engine)
    assert names(consume(engine)) == ["day"]
    day.scope = ["1001"]
    assert consume(engine) == []
    assert sessions.get_sorted_active(SID) == []


def test_schedule_retrigger_does_not_refresh_dynamic_lifetime(lorebook, engine, clock):
    add(lorebook, "day", template="schedule", keywords=["day"], cron="")
    add(lorebook, "style", keywords=["style"], duration=10, times=0)
    activate(engine, "day style")
    assert names(consume(engine)) == ["style", "day"]
    clock.advance(5)
    activate(engine, "day")
    clock.advance(6)
    assert names(consume(engine)) == ["day"]


def test_schedule_slots_are_isolated_and_purge_covers_both(lorebook, engine, sessions):
    add(lorebook, "day", template="schedule", cron="", content="group={group_id}")
    activate(engine)
    first = consume(engine)
    other = "qq:gm:3003"
    activate(engine, sid=other, group_id="3003")
    second = consume(engine, sid=other, group_id="3003")
    assert "group=2002" in first[0].text
    assert "group=3003" in second[0].text
    assert sessions.clear(SID) is True
    assert sessions.clear(SID) is False
    assert names(consume(engine, sid=other, group_id="3003")) == ["day"]
    sessions.purge(["day"])
    assert sessions.snapshot() == []


def test_retained_schedule_snapshot_reports_unlimited_runtime(
    lorebook, engine, sessions, clock
):
    add(lorebook, "day", template="schedule", cron="", duration=1, times=1)
    activate(engine)
    consume(engine)
    clock.advance(3600)
    consume(engine)
    snapshot = sessions.snapshot()[0]["entries"][0]
    assert snapshot["active"] is True
    assert snapshot["remaining_time"] is None
    assert snapshot["remaining_times"] is None
    assert snapshot["inject_count"] == 2
    assert snapshot["duration"] == 1
    assert snapshot["times"] == 1


@pytest.mark.parametrize(
    "operation", ["edit", "disable", "delete", "remove", "clear", "clear-all"]
)
def test_manual_apis_invalidate_schedule_slot(plugin, operation):
    add(plugin.lorebook, "day", template="schedule", cron="", duration=0, times=0)
    assert block(run_hook(plugin, "hi"), "worldbook_schedule")
    if operation == "edit":
        asyncio.run(plugin.api_update_entry("day", {"content": "updated day"}))
    elif operation == "disable":
        asyncio.run(plugin.api_update_entry("day", {"enabled": False}))
    elif operation == "delete":
        asyncio.run(plugin.api_delete_entry("day"))
    elif operation == "remove":
        result = asyncio.run(
            plugin.api_session_remove({"session_id": SID, "names": ["day"]})
        )
        assert result["removed"] == ["day"]
    elif operation == "clear":
        result = asyncio.run(plugin.api_session_clear({"session_id": SID}))
        assert result["cleared"] is True
    else:
        asyncio.run(plugin.api_session_clear({}))
    assert asyncio.run(plugin.api_sessions())["sessions"] == []
    if operation == "edit":
        assert "updated day" in block(run_hook(plugin, "hi"), "worldbook_schedule")
    else:
        assert block(run_hook(plugin, ""), "worldbook_schedule") == ""


def test_schedule_cron_activation_is_independent_per_session(
    lorebook, engine, clock, monkeypatch
):
    from kira_plugin_worldbook.core import entry as entry_module

    monkeypatch.setattr(
        entry_module, "previous_fire_time", lambda expression: clock.now
    )
    add(lorebook, "day", template="schedule", keywords=[], cron="* * * * *")
    activate(engine, "")
    assert names(consume(engine)) == ["day"]
    other = "qq:gm:3003"
    activate(engine, "", sid=other, group_id="3003")
    assert names(consume(engine, sid=other, group_id="3003")) == ["day"]


def test_manual_clear_does_not_reopen_consumed_cron_window(
    lorebook, engine, sessions, clock, monkeypatch
):
    from kira_plugin_worldbook.core import entry as entry_module

    monkeypatch.setattr(
        entry_module, "previous_fire_time", lambda expression: clock.now
    )
    add(lorebook, "day", template="schedule", keywords=[], cron="* * * * *")
    activate(engine, "")
    assert names(consume(engine)) == ["day"]
    sessions.clear(SID)
    assert activate(engine, "") == []
    assert consume(engine) == []
    clock.advance(60)
    activate(engine, "")
    assert names(consume(engine)) == ["day"]
