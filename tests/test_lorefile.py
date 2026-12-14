"""Lore file import/export: shapes, formats and round trips."""

from __future__ import annotations

import pytest
from kira_plugin_worldbook.core.lorefile import (
    LoreFileError,
    detect_kind,
    dump_payload,
    load_payload,
)
from kira_plugin_worldbook.core.lorefile import (
    load as load_file,
)
from kira_plugin_worldbook.core.lorefile import (
    save as save_file,
)


def test_detect_kind_by_suffix():
    assert detect_kind("a.json") == "json"
    assert detect_kind("a.YAML") == "yaml"
    assert detect_kind("a.yml") == "yaml"
    with pytest.raises(LoreFileError):
        detect_kind("a.txt")


def test_load_payload_accepts_bare_list():
    items = load_payload("json", '[{"name": "a", "content": "x"}]')
    assert items == [{"name": "a", "content": "x"}]


def test_load_payload_accepts_entries_wrapper():
    items = load_payload("json", '{"entries": [{"name": "a", "content": "x"}]}')
    assert items[0]["name"] == "a"


def test_load_payload_skips_non_dict_items():
    items = load_payload("json", '[1, {"name": "a", "content": "x"}]')
    assert items == [{"name": "a", "content": "x"}]


def test_load_payload_rejects_other_shapes():
    with pytest.raises(LoreFileError):
        load_payload("json", '"just a string"')


def test_load_payload_rejects_malformed_json():
    with pytest.raises(LoreFileError):
        load_payload("json", '{"entries": [}')


def test_load_payload_rejects_malformed_yaml():
    with pytest.raises(LoreFileError):
        load_payload("yaml", "entries: [1,")


def test_yaml_payload_round_trip(lorebook):
    lorebook.add_entries([{"name": "条目", "content": "内容", "keywords": ["触发"]}])
    text = dump_payload("yaml", lorebook.export_entries())
    assert "条目" in text
    restored = load_payload("yaml", text)
    assert restored[0]["name"] == "条目"
    assert restored[0]["keywords"] == ["触发"]


def test_json_payload_keeps_chinese_readable(lorebook):
    lorebook.add_entries([{"name": "条目", "content": "内容"}])
    text = dump_payload("json", lorebook.export_entries())
    assert "条目" in text


def test_dump_uses_the_persisted_keys_only(lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}])
    payload = load_payload("json", dump_payload("json", lorebook.export_entries()))
    assert "inject_count" not in payload[0]
    assert set(payload[0]) == {
        "template",
        "name",
        "enabled",
        "priority",
        "scope",
        "keywords",
        "probability",
        "cron",
        "holiday_filter",
        "content",
        "duration",
        "times",
    }


def test_file_round_trip(tmp_path, lorebook):
    lorebook.add_entries([{"name": "a", "content": "x"}])
    path = tmp_path / "export.yaml"
    save_file(path, lorebook.export_entries())
    assert load_file(path)[0]["name"] == "a"


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_file(tmp_path / "nope.json")
