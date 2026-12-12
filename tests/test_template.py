"""Template presets: the numbers the WebUI shows and the importer applies."""

from __future__ import annotations

import pytest
from kira_plugin_worldbook.core.template import Template


def test_all_templates_are_known():
    assert Template.values() == {
        "default",
        "common",
        "resident",
        "chance",
        "schedule",
        "user",
        "group",
    }


@pytest.mark.parametrize(
    ("name", "priority", "keywords", "duration", "times"),
    [
        ("default", 50, [], 180, 5),
        ("common", 50, [], 180, 5),
        ("resident", 10, [".*"], 0, 0),
        ("chance", 30, [".*"], 180, 1),
        ("schedule", 80, [], 86400, 1),
        ("user", 150, [".*"], 0, 0),
        ("group", 120, [".*"], 0, 0),
    ],
)
def test_template_defaults(name, priority, keywords, duration, times):
    defaults = Template(name).defaults()
    assert defaults["priority"] == priority
    assert defaults["keywords"] == keywords
    assert defaults["duration"] == duration
    assert defaults["times"] == times


def test_chance_and_schedule_specific_defaults():
    chance = Template("chance").defaults()
    assert chance["probability"] == 0.05
    assert chance["times"] == 1

    schedule = Template("schedule").defaults()
    assert schedule["cron"] == "0 0 * * *"
    assert schedule["duration"] == 86400


def test_from_data_reads_template_key():
    assert Template.from_data({"template": "resident"}) is Template.RESIDENT


def test_from_data_reads_legacy_template_key():
    assert Template.from_data({"__template_key": "chance"}) is Template.CHANCE


def test_from_data_defaults_to_default():
    assert Template.from_data({}) is Template.DEFAULT


def test_from_data_rejects_unknown_template():
    with pytest.raises(ValueError):
        Template.from_data({"template": "mystery"})


def test_defaults_returns_a_copy():
    first = Template("default").defaults()
    first["keywords"].append("mutated")
    second = Template("default").defaults()
    assert second["keywords"] == []
