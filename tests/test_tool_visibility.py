"""The model-visible tool list follows the allow_llm_write setting."""

from __future__ import annotations

import asyncio

from conftest import FakeEvent, FakeRequest
from kira_plugin_worldbook import main as plugin_main


def run(coro):
    return asyncio.run(coro)


class StubTool:
    def __init__(self, name: str) -> None:
        self.name = name


class StubToolSet:
    """Minimal stand-in for KiraAI's ToolSet."""

    def __init__(self, *names: str) -> None:
        self.tools = [StubTool(name) for name in names]

    def __contains__(self, name: str) -> bool:
        return any(tool.name == name for tool in self.tools)

    def remove(self, *names: str) -> None:
        self.tools = [tool for tool in self.tools if tool.name not in names]

    def to_list(self) -> list[dict]:
        return [
            {"type": "function", "function": {"name": tool.name}} for tool in self.tools
        ]


def make_request(*names: str) -> FakeRequest:
    req = FakeRequest()
    req.tool_set = StubToolSet(*names)
    req.tools = req.tool_set.to_list()
    req.tool_choice = "auto"
    return req


def tool_names(req: FakeRequest) -> list[str]:
    return [item["function"]["name"] for item in req.tools]


def test_write_tool_is_hidden_when_disabled(plugin):
    req = make_request(plugin_main.TOOL_NAME, "other_tool")

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert plugin_main.TOOL_NAME not in req.tool_set
    assert tool_names(req) == ["other_tool"]
    assert req.tool_choice == "auto"


def test_write_tool_stays_when_enabled(make_plugin):
    plugin = make_plugin(allow_llm_write=True)
    req = make_request(plugin_main.TOOL_NAME, "other_tool")

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert plugin_main.TOOL_NAME in req.tool_set
    assert tool_names(req) == [plugin_main.TOOL_NAME, "other_tool"]
    assert req.tool_choice == "auto"


def test_hiding_the_only_tool_disables_tool_calls(plugin):
    req = make_request(plugin_main.TOOL_NAME)

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert req.tools == []
    assert req.tool_choice == "none"


def test_requests_without_a_tool_set_filter_the_tool_list(plugin):
    req = FakeRequest()
    req.tools = make_request(plugin_main.TOOL_NAME, "other_tool").tools
    req.tool_choice = "auto"

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert tool_names(req) == ["other_tool"]
    assert req.tool_choice == "auto"


def test_requests_without_a_tool_list_are_left_alone(plugin):
    req = FakeRequest()

    run(plugin.on_llm_request(FakeEvent("hi"), req))

    assert not hasattr(req, "tool_choice")
