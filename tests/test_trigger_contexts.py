"""1.0.3/1.0.4 regression coverage for multi-decision trigger-message batches."""

from __future__ import annotations

import asyncio

from conftest import FakeEvent, FakeMessage, FakeRequest
from kira_plugin_worldbook import main as plugin_main
from kira_plugin_worldbook.core.engine import TriggerContext

SID = "qq:gm:2002"


def run(coro):
    return asyncio.run(coro)


def add_entry(plugin, **payload):
    data = {"name": "greet", "content": "hello {user_name}", "keywords": ["hi"]}
    data.update(payload)
    plugin.lorebook.add_entries([data])
    return plugin.lorebook.get(data["name"])


def message(
    message_id,
    text,
    *,
    user_id="1001",
    nickname="Alice",
    group_id="2002",
):
    item = FakeMessage(
        user_id=user_id,
        nickname=nickname,
        group_id=group_id,
        text=text,
    )
    item.message_id = message_id
    return item


def event_with(messages, ids=None):
    event = FakeEvent("batch")
    event.messages = list(messages)
    if ids is not None:
        event.extra = {"trigger_message_ids": ids}
    return event


def test_trigger_ids_read_flat_and_nested_metadata():
    event = event_with([message("a", "x")], ["a", "b"])
    assert plugin_main.WorldbookPlugin._trigger_message_ids(event) == ["a", "b"]

    event.extra = {"multi_decision": {"trigger_message_ids": ["b", 7]}}
    assert plugin_main.WorldbookPlugin._trigger_message_ids(event) == ["b", "7"]


def test_missing_trigger_ids_keep_legacy_fallback_but_present_empty_does_not():
    event = event_with([message("a", "x")])
    assert plugin_main.WorldbookPlugin._trigger_message_ids(event) is None

    event.extra = {"trigger_message_ids": []}
    assert plugin_main.WorldbookPlugin._trigger_message_ids(event) == []

    event.extra = {"trigger_message_ids": None}
    assert plugin_main.WorldbookPlugin._trigger_message_ids(event) == []

    event.extra = {"trigger_message_ids": "a"}
    assert plugin_main.WorldbookPlugin._trigger_message_ids(event) == ["a"]


def test_trigger_contexts_keep_supplied_order_and_duplicates():
    event = event_with(
        [
            message("a", "first", nickname="Alice"),
            message("b", "second", nickname="Bob"),
            message("c", "third", nickname="Carol"),
        ],
        ["c", "a", "c"],
    )

    contexts = plugin_main.WorldbookPlugin._trigger_contexts(event)

    assert [context.text for context in contexts] == ["third", "first", "third"]
    assert [context.user_name for context in contexts] == ["Carol", "Alice", "Carol"]


def test_missing_metadata_uses_the_last_batch_message():
    event = event_with([message("a", "first"), message("b", "last", nickname="Bob")])

    contexts = plugin_main.WorldbookPlugin._trigger_contexts(event)

    assert [context.text for context in contexts] == ["last"]
    assert contexts[0].user_name == "Bob"


def test_trigger_id_earlier_than_last_message_activates_and_renders_its_sender(plugin):
    add_entry(
        plugin,
        name="selfie",
        content="selfie from {user_name}",
        keywords=["自拍"],
        scope=["1001"],
    )
    trigger = message(
        "1646410730",
        "@弥灵 俯卧高抬臀部自拍一张",
        user_id="1001",
        nickname="F=ma",
    )
    later = message(
        "-272449493",
        "能做到我输入一段小说...",
        user_id="2003",
        nickname="七月三",
    )
    req = FakeRequest()

    run(plugin.on_llm_request(event_with([trigger, later], ["1646410730"]), req))

    assert req.system_prompt
    content = req.system_prompt[0].content
    assert "## [selfie]" in content
    assert "selfie from F=ma" in content
    assert "七月三" not in content


def test_each_trigger_message_matches_without_concatenating_text(plugin):
    add_entry(plugin, name="alpha", content="content of alpha", keywords=["alpha"])
    add_entry(plugin, name="beta", content="content of beta", keywords=["beta"])
    add_entry(
        plugin,
        name="cross",
        content="content of cross",
        keywords=["alpha beta"],
    )
    event = event_with(
        [message("a", "alpha"), message("b", "beta")],
        ["a", "b"],
    )
    req = FakeRequest()

    run(plugin.on_llm_request(event, req))

    content = req.system_prompt[0].content
    assert "## [alpha]" in content
    assert "## [beta]" in content
    assert "## [cross]" not in content


def test_multiple_trigger_senders_keep_their_own_scopes(plugin):
    add_entry(
        plugin,
        name="alice",
        content="hello {user_name}",
        keywords=["hi"],
        scope=["1001"],
    )
    add_entry(
        plugin,
        name="bob",
        content="hello {user_name}",
        keywords=["hi"],
        scope=["3003"],
    )
    event = event_with(
        [
            message("a", "hi", user_id="1001", nickname="Alice"),
            message("b", "hi", user_id="3003", nickname="Bob"),
        ],
        ["a", "b"],
    )
    req = FakeRequest()

    run(plugin.on_llm_request(event, req))

    content = req.system_prompt[0].content
    assert "## [alice]\nhello Alice" in content
    assert "## [bob]\nhello Bob" in content


def test_active_entry_scope_is_checked_against_trigger_messages_not_last(plugin):
    add_entry(
        plugin,
        name="alice",
        content="for {user_name}",
        keywords=["hi"],
        scope=["1001"],
    )

    first = FakeRequest()
    run(
        plugin.on_llm_request(
            event_with([message("a1", "hi", nickname="Alice")], ["a1"]),
            first,
        )
    )
    assert "## [alice]" in first.system_prompt[0].content

    # The batch's last message is still Alice's, but Bob is the only trigger.
    second = FakeRequest()
    run(
        plugin.on_llm_request(
            event_with(
                [
                    message("b1", "hello", user_id="3003", nickname="Bob"),
                    message("a2", "hi", nickname="Alice"),
                ],
                ["b1"],
            ),
            second,
        )
    )
    assert second.system_prompt == []

    third = FakeRequest()
    run(
        plugin.on_llm_request(
            event_with(
                [message("a2", "hi", nickname="Alice")],
                ["a2"],
            ),
            third,
        )
    )
    assert "## [alice]" in third.system_prompt[0].content


def test_empty_trigger_ids_do_not_activate_from_the_last_message(plugin):
    add_entry(plugin)
    req = FakeRequest()

    run(
        plugin.on_llm_request(
            event_with([message("a", "hi")], []),
            req,
        )
    )

    assert req.system_prompt == []


def test_unresolved_trigger_ids_do_not_fall_back_to_the_last_message(plugin):
    add_entry(plugin)
    req = FakeRequest()

    run(
        plugin.on_llm_request(
            event_with([message("a", "hi")], ["missing"]),
            req,
        )
    )

    assert req.system_prompt == []


def test_empty_trigger_message_text_does_not_use_an_earlier_or_last_message(plugin):
    add_entry(plugin, keywords=["hi"])
    req = FakeRequest()

    run(
        plugin.on_llm_request(
            event_with(
                [message("a", "   "), message("b", "hi")],
                ["a"],
            ),
            req,
        )
    )

    assert req.system_prompt == []


def test_empty_or_unresolved_trigger_ids_still_consume_active_entries(plugin):
    add_entry(
        plugin,
        name="stay",
        template="resident",
        keywords=[".*"],
        duration=0,
        times=0,
        content="always here",
    )
    first = FakeRequest()
    run(
        plugin.on_llm_request(
            event_with([message("a", "hi")], ["a"]),
            first,
        )
    )
    assert "## [stay]" in first.system_prompt[0].content

    for ids in ([], ["missing"]):
        req = FakeRequest()
        run(
            plugin.on_llm_request(
                event_with([message("b", "unrelated")], ids),
                req,
            )
        )
        assert "## [stay]" in req.system_prompt[0].content


def test_empty_or_unresolved_trigger_ids_consume_active_but_do_not_activate(plugin):
    add_entry(
        plugin,
        name="stay",
        template="resident",
        keywords=["seed"],
        duration=0,
        times=0,
        content="always here",
    )
    add_entry(plugin, name="greet", keywords=["hi"], content="hello {user_name}")

    first = FakeRequest()
    run(
        plugin.on_llm_request(
            event_with([message("a", "seed")], ["a"]),
            first,
        )
    )
    assert "## [stay]" in first.system_prompt[0].content

    # [] covers silent/subagent rounds; the unresolved ID covers a retry whose
    # pending trigger IDs are not in the published batch.
    for ids in ([], ["pending-not-in-batch"]):
        req = FakeRequest()
        run(
            plugin.on_llm_request(
                event_with([message("b", "hi")], ids),
                req,
            )
        )
        assert "## [stay]" in req.system_prompt[0].content
        assert "## [greet]" not in req.system_prompt[0].content


def test_retry_like_event_keeps_the_original_trigger_contexts(plugin):
    trigger = message("1646410730", "自拍", nickname="F=ma")
    later = message("-272449493", "later", nickname="七月三")
    original = event_with([trigger, later], ["1646410730"])
    retry = event_with(
        list(original.messages), list(original.extra["trigger_message_ids"])
    )

    original_contexts = plugin_main.WorldbookPlugin._trigger_contexts(original)
    retry_contexts = plugin_main.WorldbookPlugin._trigger_contexts(retry)

    assert [context.text for context in original_contexts] == ["自拍"]
    assert [context.text for context in retry_contexts] == ["自拍"]
    assert [context.user_id for context in retry_contexts] == ["1001"]


def test_trigger_contexts_do_not_leak_between_events(plugin):
    first = event_with([message("a1", "first")], ["a1"])
    second = event_with([message("a2", "second")], ["a2"])

    assert [
        context.text for context in plugin_main.WorldbookPlugin._trigger_contexts(first)
    ] == ["first"]
    assert [
        context.text
        for context in plugin_main.WorldbookPlugin._trigger_contexts(second)
    ] == ["second"]


def test_new_trigger_after_batch_is_taken_only_applies_to_next_event():
    first = event_with(
        [message("a", "alpha"), message("b", "beta")],
        ["a"],
    )
    first_contexts = plugin_main.WorldbookPlugin._trigger_contexts(first)

    # multi-decision has taken the first batch. A new trigger admitted for the
    # next round must not change the IDs or contexts the first event resolves.
    next_event = event_with(
        [message("a", "alpha"), message("b", "beta"), message("c", "gamma")],
        ["c"],
    )
    next_contexts = plugin_main.WorldbookPlugin._trigger_contexts(next_event)

    assert first.extra["trigger_message_ids"] == ["a"]
    assert [context.text for context in first_contexts] == ["alpha"]
    assert [context.text for context in next_contexts] == ["gamma"]


def test_consume_contexts_renders_an_entry_once_when_several_contexts_match(
    lorebook, engine
):
    lorebook.add_entries(
        [
            {
                "name": "greet",
                "content": "hello {user_name}",
                "keywords": ["hi"],
                "template": "common",
            }
        ]
    )
    contexts = [
        TriggerContext(
            text="hi",
            user_id="1001",
            group_id="2002",
            user_name="Alice",
        ),
        TriggerContext(
            text="hi",
            user_id="1001",
            group_id="2002",
            user_name="Alicia",
        ),
    ]

    engine.decide_contexts(session_id=SID, contexts=contexts)
    sections = engine.consume_contexts(session_id=SID, contexts=contexts)

    assert len(sections) == 1
    assert sections[0].name == "greet"
    assert "hello Alice" in sections[0].text
    assert "Alicia" not in sections[0].text
