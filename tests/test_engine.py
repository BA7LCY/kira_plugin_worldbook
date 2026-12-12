"""WorldbookEngine: decide/consume flow, ordering and the injection budget."""

from __future__ import annotations

from kira_plugin_worldbook.core.engine import WorldbookEngine

SID = "qq:gm:2002"


def decide(engine, text="hi"):
    return engine.decide(
        session_id=SID,
        text=text,
        user_id="1001",
        group_id="2002",
        is_admin=False,
    )


def consume(engine, user_name="Alice"):
    return engine.consume(
        session_id=SID,
        user_id="1001",
        group_id="2002",
        user_name=user_name,
    )


def add(lorebook, name, **overrides):
    payload = {
        "name": name,
        "content": f"content of {name}",
        "keywords": ["hi"],
        "priority": 50,
        "template": "common",
    }
    payload.update(overrides)
    return lorebook.add_entries([payload])


def test_decide_returns_only_matching_entries(lorebook, engine):
    add(lorebook, "hit", keywords=["hi"])
    add(lorebook, "miss", keywords=["nope"])
    assert [e.name for e in decide(engine, "hi there")] == ["hit"]


def test_decide_attaches_to_the_session(lorebook, engine, sessions):
    add(lorebook, "hit")
    decide(engine)
    assert [e.name for e in sessions.get_sorted_active(SID)] == ["hit"]


def test_decide_without_matches_returns_empty(lorebook, engine):
    add(lorebook, "hit")
    assert decide(engine, "no trigger words here") == []


def test_consume_returns_nothing_without_a_previous_activation(engine):
    assert consume(engine) == []


def test_sections_use_the_original_header_format(lorebook, engine):
    add(lorebook, "greet", content="hello there")
    decide(engine)
    assert [s.text for s in consume(engine)] == ["## [greet]\nhello there"]


def test_consume_orders_by_priority(lorebook, engine, cfg):
    cfg.max_inject_count = 0
    add(lorebook, "late", priority=80)
    add(lorebook, "early", priority=10)
    decide(engine)
    assert [s.text.splitlines()[0] for s in consume(engine)] == [
        "## [early]",
        "## [late]",
    ]


def test_consume_counts_injections(lorebook, engine, sessions):
    add(lorebook, "greet", duration=0, times=0)
    decide(engine)
    consume(engine)
    entry = sessions.get_sorted_active(SID)[0]
    assert entry._inject_count == 1


def test_injection_limit_truncates_without_consuming(lorebook, engine, cfg, sessions):
    cfg.max_inject_count = 1
    add(
        lorebook,
        "first",
        template="chance",
        probability=1,
        priority=10,
        duration=0,
        times=0,
    )
    add(
        lorebook,
        "second",
        template="chance",
        probability=1,
        priority=20,
        duration=0,
        times=0,
    )
    decide(engine)

    sections = consume(engine)
    assert [s.text.splitlines()[0] for s in sections] == ["## [first]"]

    by_name = {e.name: e for e in sessions.get_sorted_active(SID)}
    assert by_name["first"]._inject_count == 1
    assert by_name["second"]._inject_count == 0
    assert by_name["second"].active is True

    cfg.max_inject_count = 0
    sections = consume(engine)
    assert [s.text.splitlines()[0] for s in sections] == ["## [first]", "## [second]"]
    assert {e.name: e for e in sessions.get_sorted_active(SID)}[
        "second"
    ]._inject_count == 1


def test_disabled_entry_is_never_consumed(lorebook, engine, sessions):
    add(lorebook, "greet")
    decide(engine)
    lorebook.get("greet").enabled = False
    assert consume(engine) == []


def test_entry_content_is_rendered_with_variables(lorebook, engine):
    add(lorebook, "greet", content="hello {user}, it is {time} for {entry_name}")
    decide(engine)
    section = consume(engine, user_name="Alice")[0].text
    assert "hello Alice(1001)" in section
    assert "for greet" in section


def test_entries_are_flagged_for_the_right_zone(lorebook, engine, cfg):
    cfg.max_inject_count = 0
    add(lorebook, "sticky", template="resident", keywords=[".*"], duration=0, times=0)
    add(lorebook, "normal")
    decide(engine)

    assert [(s.name, s.system, s.schedule) for s in consume(engine)] == [
        ("sticky", True, False),
        ("normal", False, False),
    ]


def test_schedule_entries_are_flagged_for_the_system_zone(lorebook, engine, sessions):
    add(
        lorebook,
        "day",
        template="schedule",
        keywords=[],
        cron="* * * * *",
        duration=86400,
        times=0,
    )
    entry = lorebook.get("day")
    assert entry is not None
    entry.on_cron_triggered()
    sessions.attach(SID, [entry])

    assert [(s.name, s.system, s.schedule) for s in consume(engine)] == [
        ("day", True, True)
    ]


def test_system_zone_variables_are_frozen(lorebook, engine):
    add(
        lorebook,
        "sticky",
        template="resident",
        keywords=[".*"],
        duration=0,
        times=0,
        content="who={user} when={time} where={group_id}",
    )
    decide(engine)

    text = consume(engine, user_name="Alice")[0].text
    assert "who=当前用户" in text
    assert "when=（时间见系统提醒）" in text
    assert "where=2002" in text


def test_build_block_matches_the_original_padding():
    assert WorldbookEngine.build_block([]) == ""
    assert (
        WorldbookEngine.build_block(["## [a]\nx", "## [b]\ny"])
        == "\n\n## [a]\nx\n\n## [b]\ny\n\n"
    )


def test_disabled_entries_never_enter_a_session(lorebook, engine):
    add(lorebook, "off", enabled=False)
    assert decide(engine) == []
