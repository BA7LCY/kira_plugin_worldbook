"""Packaging checks: the entry script must load the way KiraAI loads it."""

from __future__ import annotations

import importlib.util
import json
import sys
import types

PLUGIN_ID = "kira_plugin_worldbook"


def _load_entry(plugin_dir):
    """Mirror core/plugin/manager.py: a synthetic ``plugins.<id>`` package."""
    saved = {
        name: mod
        for name, mod in sys.modules.items()
        if name == "plugins" or name.startswith("plugins." + PLUGIN_ID)
    }
    for name in saved:
        sys.modules.pop(name, None)

    pkg = types.ModuleType("plugins")
    pkg.__path__ = [str(plugin_dir.parent)]
    sys.modules["plugins"] = pkg

    sub = types.ModuleType("plugins." + PLUGIN_ID)
    sub.__path__ = [str(plugin_dir)]
    sys.modules[sub.__name__] = sub

    spec = importlib.util.spec_from_file_location(
        "plugins." + PLUGIN_ID + ".main", plugin_dir / "main.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        for name in [
            n for n in sys.modules if n == "plugins" or n.startswith("plugins.")
        ]:
            sys.modules.pop(name, None)
        sys.modules.update(saved)
    return module


def test_entry_loads_under_the_host_synthetic_package(plugin_dir):
    module = _load_entry(plugin_dir)
    assert hasattr(module, "WorldbookPlugin")
    assert module.VERSION == "1.0.0"


def test_manifest_matches_the_directory_name(plugin_dir):
    manifest = json.loads((plugin_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["plugin_id"] == plugin_dir.name == PLUGIN_ID
    for key in ("display_name", "version", "author", "description"):
        assert manifest[key]
    assert manifest["version"] == "1.0.0"
    assert manifest["icon"] == "logo.png"
    assert manifest["locales"]["zh"]["display_name"]


def test_plugin_icon_stays_small(plugin_dir):
    icon = plugin_dir / "logo.png"
    assert icon.is_file()
    assert icon.stat().st_size <= 10 * 1024


def test_schema_keys_are_declared_by_the_plugin(plugin_dir):
    schema = json.loads((plugin_dir / "schema.json").read_text(encoding="utf-8"))
    assert set(schema) == {
        "max_inject_count",
        "allow_same_priority",
        "allow_llm_write",
    }
    assert schema["max_inject_count"]["default"] == 6
    assert schema["allow_llm_write"]["default"] is False
