"""main.py: host hook wiring, the LLM tool and the WebUI API contract."""

from __future__ import annotations

import asyncio
import json
import logging
from types import SimpleNamespace

import pytest
from conftest import FakeEvent, FakeMessage, FakeRequest
from kira_plugin_worldbook import main as plugin_main


def run(coro):
    return asyncio.run(coro)


def add_entry(plugin, **payload):
    data = {"name": "greet", "content": "hello {user_name}", "keywords": ["hi"]}
    data.update(payload)
    plugin.lorebook.add_entries([data])


def test_hook_puts_the_moving_block_in_the_dynamic_slot(plugin):
    add_entry(plugin)
    req = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("hi there"), req))

    assert req.user_prompt == []
    assert len(req.system_prompt) == 1
    prompt = req.system_prompt[0]
    assert prompt.name == "time"
    assert prompt.source == "kira_plugin_worldbook"
    assert prompt.persist is False
    assert prompt.end == ""
    assert prompt.content == "\n\n## [greet]\nhello Alice\n\n"


def test_hook_is_idempotent_on_the_same_request(plugin):
    add_entry(plugin)
    req = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("hi"), req))
    run(plugin.on_llm_request(FakeEvent("hi again"), req))

    assert len(req.system_prompt) == 1


def test_injection_is_not_logged_at_info(plugin, caplog):
    add_entry(
        plugin, name="stay", template="resident", keywords=[".*"], duration=0, times=0
    )

    with caplog.at_level(logging.INFO, logger="worldbook-tests"):
        run(plugin.on_llm_request(FakeEvent("hi"), FakeRequest()))

    assert "injected" not in caplog.text


def test_hook_reads_text_from_only_the_last_batch_message(plugin):
    add_entry(plugin, keywords=["second"])
    event = FakeEvent("first")
    event.messages.append(FakeMessage(text="second"))
    req = FakeRequest()

    run(plugin.on_llm_request(event, req))

    assert req.system_prompt
    assert "## [greet]" in req.system_prompt[0].content


def test_hook_ignores_earlier_batch_messages(plugin):
    add_entry(plugin, keywords=["first"])
    event = FakeEvent("first")
    event.messages.append(FakeMessage(text="second"))
    req = FakeRequest()

    run(plugin.on_llm_request(event, req))

    assert req.system_prompt == []


def test_hook_does_not_fall_back_when_last_batch_message_is_empty(plugin):
    add_entry(plugin, keywords=["first"])
    event = FakeEvent("first")
    event.messages.append(FakeMessage(text="   "))
    event.message_str = "first"
    req = FakeRequest()

    run(plugin.on_llm_request(event, req))

    assert req.system_prompt == []


def test_hook_uses_batch_text_only_when_the_batch_has_no_messages(plugin):
    add_entry(plugin, keywords=["first"])
    event = FakeEvent("first")
    event.messages = []
    event.message_str = "first"
    req = FakeRequest()

    run(plugin.on_llm_request(event, req))

    assert req.system_prompt
    assert "## [greet]" in req.system_prompt[0].content


def test_active_entry_keeps_injecting_on_a_non_matching_round(plugin):
    add_entry(plugin, keywords=["hi"], duration=180, times=5)
    first = FakeRequest()
    later = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("hi"), first))
    run(plugin.on_llm_request(FakeEvent("unrelated text"), later))

    assert first.system_prompt
    assert "## [greet]" in later.system_prompt[0].content


@pytest.mark.skipif(not plugin_main.CRONITER_AVAILABLE, reason="croniter is missing")
def test_hook_still_activates_an_open_cron_window(plugin):
    add_entry(
        plugin,
        name="scheduled",
        template="schedule",
        keywords=[],
        cron="* * * * *",
        duration=3600,
        times=0,
    )
    req = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("unrelated text"), req))

    assert req.system_prompt
    assert any("## [scheduled]" in p.content for p in req.system_prompt)


def test_hook_stays_silent_without_a_message(plugin):
    add_entry(plugin, keywords=[".*"])
    req = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("   "), req))

    assert req.system_prompt == []


def test_dynamic_block_follows_the_host_clock(plugin):
    add_entry(plugin)
    req = FakeRequest()
    req.system_prompt.append(plugin_main.Prompt("clock", name="time", source="system"))

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert [p.name for p in req.system_prompt] == ["time", "time"]
    assert req.system_prompt[0].source == "system"
    assert req.system_prompt[1].source == "kira_plugin_worldbook"


def test_resident_block_sits_before_the_host_clock(plugin):
    add_entry(
        plugin, name="stay", template="resident", keywords=[".*"], duration=0, times=0
    )
    add_entry(plugin, name="move", content="moving", keywords=["hi"])
    req = FakeRequest()
    req.system_prompt.append(plugin_main.Prompt("clock", name="time", source="system"))

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert [p.name for p in req.system_prompt] == ["worldbook_system", "time", "time"]
    assert req.system_prompt[0].source == "kira_plugin_worldbook"
    assert req.system_prompt[1].source == "system"
    assert req.system_prompt[2].source == "kira_plugin_worldbook"
    assert "## [stay]" in req.system_prompt[0].content
    assert "## [move]" in req.system_prompt[2].content


def test_resident_and_schedule_blocks_precede_the_host_clock(plugin):
    add_entry(
        plugin, name="stay", template="resident", keywords=[".*"], duration=0, times=0
    )
    add_entry(
        plugin,
        name="day",
        template="schedule",
        keywords=[],
        cron="* * * * *",
        duration=86400,
        times=0,
    )
    day = plugin.lorebook.get("day")
    assert day is not None
    day.on_cron_triggered()
    plugin.sessions.attach("qq:gm:2002", [day])

    req = FakeRequest()
    req.system_prompt.append(plugin_main.Prompt("clock", name="time", source="system"))

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert [p.name for p in req.system_prompt] == [
        "worldbook_system",
        "worldbook_schedule",
        "time",
    ]
    assert req.system_prompt[0].source == "kira_plugin_worldbook"
    assert req.system_prompt[1].source == "kira_plugin_worldbook"
    assert req.system_prompt[2].source == "system"
    assert "## [stay]" in req.system_prompt[0].content
    assert "## [day]" in req.system_prompt[1].content


def test_empty_notice_round_keeps_active_stable_blocks(plugin):
    add_entry(
        plugin, name="stay", template="resident", keywords=[".*"], duration=0, times=0
    )
    add_entry(
        plugin,
        name="day",
        template="schedule",
        keywords=[],
        cron="* * * * *",
        duration=86400,
        times=0,
    )
    day = plugin.lorebook.get("day")
    assert day is not None
    day.on_cron_triggered()
    plugin.sessions.attach("qq:gm:2002", [day])

    normal = FakeRequest()
    normal.system_prompt.append(
        plugin_main.Prompt("clock", name="time", source="system")
    )
    run(plugin.on_llm_request(FakeEvent("hi"), normal))

    notice_event = FakeEvent("")
    notice_event.messages[0].is_notice = True
    notice = FakeRequest()
    notice.system_prompt.append(
        plugin_main.Prompt("clock", name="time", source="system")
    )
    run(plugin.on_llm_request(notice_event, notice))

    assert [p.name for p in notice.system_prompt] == [
        "worldbook_system",
        "worldbook_schedule",
        "time",
    ]
    assert notice.system_prompt[0].content == normal.system_prompt[0].content
    assert notice.system_prompt[1].content == normal.system_prompt[1].content


def test_resident_entries_go_to_the_stable_system_block(plugin):
    add_entry(plugin, template="resident", keywords=[".*"], duration=0, times=0)
    req = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert req.user_prompt == []
    assert [p.name for p in req.system_prompt] == ["worldbook_system"]
    assert "## [greet]" in req.system_prompt[0].content
    assert "当前用户" in req.system_prompt[0].content


def test_hook_counts_exactly_one_injection(plugin):
    add_entry(plugin, duration=0, times=0)
    req = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("hi"), req))
    sessions = plugin.sessions.snapshot()

    assert sessions[0]["session_id"] == "qq:gm:2002"
    assert sessions[0]["entries"][0]["inject_count"] == 1


def test_hook_uses_scope_against_sender_and_group(plugin):
    add_entry(plugin, scope=["1001"])

    matching = FakeRequest()
    run(
        plugin.on_llm_request(
            FakeEvent("hi", message=FakeMessage(user_id="1001")), matching
        )
    )
    assert matching.system_prompt

    other = FakeRequest()
    run(
        plugin.on_llm_request(
            FakeEvent("hi", message=FakeMessage(user_id="5555")), other
        )
    )
    assert other.system_prompt == []


def test_hook_resolves_the_admin_scope_for_the_webui_sender(plugin):
    add_entry(plugin, scope=["admin"])
    req = FakeRequest()

    run(
        plugin.on_llm_request(
            FakeEvent("hi", message=FakeMessage(user_id="admin")), req
        )
    )

    assert req.system_prompt


def test_hook_rebuilds_the_session_id_when_event_lacks_one(plugin):
    add_entry(plugin, duration=0, times=0)
    event = FakeEvent("hi")
    event.sid = ""
    event.session = SimpleNamespace(
        adapter_name="qq", session_type="gm", session_id="2002"
    )

    run(plugin.on_llm_request(event, FakeRequest()))

    assert plugin.sessions.snapshot()[0]["session_id"] == "qq:gm:2002"


def test_hook_does_nothing_before_initialize(data_dir):
    from kira_plugin_worldbook.main import WorldbookPlugin

    fresh = WorldbookPlugin(SimpleNamespace(get_plugin_data_dir=lambda: data_dir), {})
    req = FakeRequest()
    run(fresh.on_llm_request(FakeEvent("hi"), req))
    assert req.system_prompt == []


def test_page_serves_the_web_folder(plugin):
    page = plugin.dashboard_page()
    assert page.source == "./web"


def test_tool_is_disabled_by_default(plugin):
    answer = run(plugin.worldbook_add_entry(FakeEvent("hi"), name="n", content="c"))
    assert answer.startswith("Worldbook entry add skipped:")
    assert plugin.lorebook.get("n") is None


def test_tool_adds_an_entry_when_enabled(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    answer = run(
        plugin.worldbook_add_entry(
            FakeEvent("hi"),
            name="cats",
            content="cats rule",
            keywords="cat, 猫",
        )
    )

    assert answer == "Worldbook entry added: cats (template=common)"
    entry = plugin.lorebook.get("cats")
    assert entry.keywords == ["cat", "猫"]


def test_tool_falls_back_to_the_name_as_keyword(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    run(plugin.worldbook_add_entry(FakeEvent("hi"), name="cats", content="cats rule"))
    assert plugin.lorebook.get("cats").keywords == ["cats"]


def test_tool_rejects_long_names(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    answer = run(
        plugin.worldbook_add_entry(FakeEvent("hi"), name="x" * 11, content="body")
    )
    assert "no more than 10 characters" in answer


def test_tool_rejects_duplicates(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    run(plugin.worldbook_add_entry(FakeEvent("hi"), name="cats", content="one"))
    answer = run(
        plugin.worldbook_add_entry(FakeEvent("hi"), name="cats", content="two")
    )
    assert "already exists" in answer


def test_tool_validates_cron_for_schedule_entries(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    answer = run(
        plugin.worldbook_add_entry(
            FakeEvent("hi"),
            name="nine",
            content="nine am",
            template="schedule",
            cron="nope",
        )
    )
    assert "invalid cron expression" in answer


def test_tool_accepts_a_valid_cron_for_schedule_entries(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    answer = run(
        plugin.worldbook_add_entry(
            FakeEvent("hi"),
            name="nine",
            content="nine am",
            template="schedule",
            cron="0 9 * * *",
        )
    )
    assert answer.endswith("(template=schedule)")
    assert plugin.lorebook.get("nine").cron == "0 9 * * *"


def test_tool_clamps_chance_probability(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    run(
        plugin.worldbook_add_entry(
            FakeEvent("hi"),
            name="lucky",
            content="x",
            template="chance",
            probability=9,
        )
    )
    assert plugin.lorebook.get("lucky").probability == 1.0


def test_tool_scopes_user_and_group_entries(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    run(
        plugin.worldbook_add_entry(
            FakeEvent("hi"),
            name="mine",
            content="x",
            template="user",
            target_id="1001",
        )
    )
    assert plugin.lorebook.get("mine").scope == ["1001"]


def test_status_reports_configuration_and_templates(plugin):
    status = run(plugin.api_status())
    assert status["plugin_id"] == "kira_plugin_worldbook"
    assert status["version"] == plugin_main.VERSION
    assert status["config"]["max_inject_count"] == 6
    assert set(status["templates"]) == {
        "default",
        "common",
        "resident",
        "chance",
        "schedule",
        "user",
        "group",
    }
    assert status["template_defaults"]["resident"]["priority"] == 10
    assert status["session_count"] == 0
    assert status["holiday_filters"] == ["ignore", "workday", "holiday"]


def test_entries_api_returns_snapshots(plugin):
    add_entry(plugin)
    payload = run(plugin.api_entries())
    assert payload["count"] == 1
    assert payload["entries"][0]["name"] == "greet"
    assert "cron_window_open" in payload["entries"][0]


def test_create_entry_api(plugin):
    payload = run(
        plugin.api_create_entry(
            {
                "name": "new",
                "content": "body",
                "keywords": ["k"],
                "priority": 12,
            }
        )
    )
    assert payload["ok"] is True
    assert payload["entry"]["name"] == "new"
    assert plugin.lorebook.get("new").priority == 12


def test_create_entry_api_requires_name_and_content(plugin):
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_create_entry({"name": "", "content": "body"}))
    assert info.value.status_code == 400


def test_create_entry_api_rejects_duplicates(plugin):
    run(plugin.api_create_entry({"name": "dup", "content": "one"}))
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_create_entry({"name": "dup", "content": "two"}))
    assert info.value.status_code == 409


def test_update_entry_api_renames(plugin):
    run(plugin.api_create_entry({"name": "old", "content": "body"}))
    payload = run(plugin.api_update_entry("old", {"name": "new"}))
    assert payload["entry"]["name"] == "new"
    assert plugin.lorebook.get("old") is None


def test_update_entry_api_reports_missing_entries(plugin):
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_update_entry("nope", {"content": "x"}))
    assert info.value.status_code == 404


def test_update_entry_api_rejects_blank_content(plugin):
    run(plugin.api_create_entry({"name": "a", "content": "body"}))
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_update_entry("a", {"content": "   "}))
    assert info.value.status_code == 400


def test_delete_entry_api(plugin):
    run(plugin.api_create_entry({"name": "a", "content": "body"}))
    assert run(plugin.api_delete_entry("a"))["removed"] == ["a"]
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_delete_entry("a"))
    assert info.value.status_code == 404


def test_import_api_skips_existing_entries(plugin):
    run(plugin.api_create_entry({"name": "kept", "content": "body"}))
    payload = {
        "filename": "book.json",
        "content": json.dumps(
            {
                "entries": [
                    {"name": "kept", "content": "other"},
                    {"name": "fresh", "content": "new body"},
                ]
            }
        ),
    }
    result = run(plugin.api_import_entries(payload))
    assert result["added"] == ["fresh"]
    assert result["added_count"] == 1
    assert result["skipped_count"] == 1
    assert plugin.lorebook.get("kept").content == "body"


def test_import_api_rejects_unknown_suffix(plugin):
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_import_entries({"filename": "book.txt", "content": "[]"}))
    assert info.value.status_code == 400


def test_import_api_rejects_empty_body(plugin):
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_import_entries({"filename": "book.json", "content": ""}))
    assert info.value.status_code == 400


def test_create_group_entry_requires_scope(plugin):
    with pytest.raises(plugin_main.HTTPException) as info:
        run(
            plugin.api_create_entry(
                {"name": "g", "content": "x", "template": "group"}
            )
        )
    assert info.value.status_code == 400
    assert plugin.lorebook.get("g") is None


def test_update_to_group_without_scope_rejected(plugin):
    run(plugin.api_create_entry({"name": "a", "content": "body"}))
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_update_entry("a", {"template": "group", "scope": []}))
    assert info.value.status_code == 400
    run(plugin.api_update_entry("a", {"template": "group", "scope": ["123"]}))
    assert plugin.lorebook.get("a").scope == ["123"]


def test_import_api_rejects_malformed_json(plugin):
    with pytest.raises(plugin_main.HTTPException) as info:
        run(
            plugin.api_import_entries(
                {"filename": "book.json", "content": "{bad json"}
            )
        )
    assert info.value.status_code == 400


def test_import_api_rejects_group_entry_without_scope(plugin):
    payload = {
        "filename": "book.json",
        "content": json.dumps(
            {"entries": [{"name": "g", "content": "x", "template": "group"}]}
        ),
    }
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_import_entries(payload))
    assert info.value.status_code == 400


def test_slash_entry_name_can_be_updated_and_deleted(plugin):
    run(plugin.api_create_entry({"name": "a/b", "content": "body"}))
    run(plugin.api_update_entry("a/b", {"content": "changed"}))
    assert plugin.lorebook.get("a/b").content == "changed"
    assert run(plugin.api_delete_entry("a/b"))["removed"] == ["a/b"]


def test_export_api_returns_text_for_download(plugin):
    add_entry(plugin)
    payload = run(plugin.api_export_entries({"format": "yaml"}))
    assert payload["filename"] == "worldbook_entries.yaml"
    assert payload["mime"] == "application/yaml"
    assert "hello {user_name}" in payload["content"]


def test_export_api_can_filter_names(plugin):
    add_entry(plugin, name="a", content="one")
    add_entry(plugin, name="b", content="two")
    payload = run(plugin.api_export_entries({"format": "json", "names": ["b"]}))
    data = json.loads(payload["content"])
    assert [item["name"] for item in data["entries"]] == ["b"]


def test_export_api_rejects_unknown_format(plugin):
    add_entry(plugin)
    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_export_entries({"format": "xml"}))
    assert info.value.status_code == 400


def test_sessions_api_after_an_injection(plugin):
    add_entry(plugin, duration=0, times=0)
    run(plugin.on_llm_request(FakeEvent("hi"), FakeRequest()))

    sessions = run(plugin.api_sessions())["sessions"]
    assert sessions[0]["session_id"] == "qq:gm:2002"
    assert sessions[0]["entries"][0]["name"] == "greet"


def test_session_remove_api(plugin):
    add_entry(plugin, duration=0, times=0)
    run(plugin.on_llm_request(FakeEvent("hi"), FakeRequest()))

    result = run(
        plugin.api_session_remove({"session_id": "qq:gm:2002", "names": ["greet"]})
    )
    assert result["removed"] == ["greet"]
    assert run(plugin.api_sessions())["sessions"] == []


def test_session_clear_api(plugin):
    add_entry(plugin, duration=0, times=0)
    run(plugin.on_llm_request(FakeEvent("hi"), FakeRequest()))

    first = run(plugin.api_session_clear({"session_id": "qq:gm:2002"}))
    assert first["cleared"] is True
    assert run(plugin.api_session_clear({}))["cleared"] == "all"


def test_clean_payload_rejects_bad_cron(plugin):
    with pytest.raises(plugin_main.HTTPException) as info:
        plugin._clean_payload({"cron": "nope"})
    assert info.value.status_code == 400


def test_clean_payload_rejects_unknown_template(plugin):
    with pytest.raises(plugin_main.HTTPException):
        plugin._clean_payload({"template": "mystery"})


def test_clean_payload_rejects_unknown_holiday_filter(plugin):
    with pytest.raises(plugin_main.HTTPException):
        plugin._clean_payload({"holiday_filter": "party"})


def test_clean_payload_normalises_values(plugin):
    fields = plugin._clean_payload(
        {
            "name": "  spaced  ",
            "keywords": "a, b\nc,,",
            "scope": [" 1001 ", ""],
            "probability": 3,
            "duration": -5,
            "times": -2,
        }
    )
    assert fields["name"] == "spaced"
    assert fields["keywords"] == ["a", "b", "c"]
    assert fields["scope"] == ["1001"]
    assert fields["probability"] == 1.0
    assert fields["duration"] == 0
    assert fields["times"] == 0


def test_unknown_keys_are_ignored_by_the_api(plugin):
    payload = run(
        plugin.api_create_entry(
            {
                "name": "a",
                "content": "body",
                "inject_count": 99,
                "nonsense": True,
            }
        )
    )
    assert payload["entry"]["inject_count"] == 0


def test_import_api_accepts_astrbot_entry_storage(plugin):
    payload = {
        "filename": "astrbot_plugin_worldbook_config.json",
        "content": "\ufeff"
        + json.dumps(
            {
                "max_inject_count": 6,
                "allow_same_priority": True,
                "entry_storage": [
                    {
                        "name": "legacy",
                        "content": "old body",
                        "__template_key": "resident",
                    }
                ],
            },
            ensure_ascii=False,
        ),
    }

    result = run(plugin.api_import_entries(payload))

    assert result["added"] == ["legacy"]
    assert plugin.lorebook.get("legacy").template.value == "resident"


def test_import_api_replace_all_swaps_the_catalogue(plugin):
    run(plugin.api_create_entry({"name": "old", "content": "body"}))
    payload = {
        "filename": "book.json",
        "content": json.dumps({"entries": [{"name": "fresh", "content": "new"}]}),
        "replace": True,
    }

    result = run(plugin.api_import_entries(payload))

    assert result["replaced"] is True
    assert result["added"] == ["fresh"]
    assert result["removed_count"] == 1
    assert plugin.lorebook.get("old") is None


def test_replace_import_keeps_the_catalogue_on_bad_input(plugin):
    run(plugin.api_create_entry({"name": "old", "content": "body"}))
    payload = {
        "filename": "book.json",
        "content": json.dumps({"entries": [{"name": "broken"}]}),
        "replace": True,
    }

    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_import_entries(payload))

    assert info.value.status_code == 400
    assert plugin.lorebook.get("old") is not None


def test_settings_api_round_trip(plugin, monkeypatch):
    monkeypatch.setattr(plugin, "_plugin_config_path", lambda: None)

    result = run(
        plugin.api_save_settings(
            {
                "max_inject_count": 9,
                "allow_same_priority": False,
                "allow_llm_write": True,
            }
        )
    )

    assert result["config"] == {
        "max_inject_count": 9,
        "allow_same_priority": False,
        "allow_llm_write": True,
    }
    assert plugin.cfg.max_inject_count == 9
    assert plugin.cfg.allow_same_priority is False
    assert run(plugin.api_get_settings())["config"]["max_inject_count"] == 9


def test_settings_api_rejects_a_broken_number(plugin, monkeypatch):
    monkeypatch.setattr(plugin, "_plugin_config_path", lambda: None)

    with pytest.raises(plugin_main.HTTPException) as info:
        run(plugin.api_save_settings({"max_inject_count": "lots"}))

    assert info.value.status_code == 400
    assert plugin.cfg.max_inject_count == 6
