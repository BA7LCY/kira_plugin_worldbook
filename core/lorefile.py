"""Lore file import and export (JSON / YAML)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .entry import LoreEntry
from .log import logger

YAML_SUFFIXES = {".yaml", ".yml"}

SHAPE_HINT = (
    '无法识别世界书文件：请使用条目列表、{"entries": [...]}、'
    "或 AstrBot 世界书配置文件（entry_storage）。"
)


class LoreFileError(ValueError):
    """Raised when a lore payload cannot be parsed."""


def _parse_yaml(text: str) -> Any:
    import yaml

    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise LoreFileError(f"无法解析 YAML 文件：{e}") from e


def _parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as e:
        raise LoreFileError(f"无法解析 JSON 文件：{e}") from e


def _parse(kind: str, text: str) -> Any:
    if kind == "json":
        return _parse_json(text)
    if kind == "yaml":
        return _parse_yaml(text)
    raise LoreFileError(f"unsupported type: {kind}")


def detect_kind(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".json":
        return "json"
    if suffix in YAML_SUFFIXES:
        return "yaml"
    raise LoreFileError(f"unsupported file type: {filename}")


def load_payload(kind: str, text: str) -> list[dict[str, Any]]:
    """Parse a lore payload into a list of entry dicts.

    Accepted shapes: a bare list of dicts, ``{"entries": [...]}``, or an AstrBot
    plugin config file that keeps the entries under ``entry_storage``. Files
    written with a UTF-8 BOM are accepted too.
    """
    # AstrBot saves its config with a BOM, which json.loads rejects.
    data = _parse(kind, text.lstrip("\ufeff"))

    if isinstance(data, dict):
        if "entry_storage" in data:
            data = data["entry_storage"]
        elif "entries" in data:
            data = data["entries"]

    if not isinstance(data, list):
        raise LoreFileError(SHAPE_HINT)

    items: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            logger.warning(f"[lorefile] skipped non-dict item: {item!r}")
            continue
        items.append(item)

    return items


def dump_payload(kind: str, entries: list[LoreEntry]) -> str:
    data = {"entries": [e.to_dict() for e in entries]}

    if kind == "json":
        return json.dumps(data, ensure_ascii=False, indent=2)

    import yaml

    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(str(path))

    kind = detect_kind(path.name)
    return load_payload(kind, path.read_text(encoding="utf-8"))


def save(path: Path, entries: list[LoreEntry]) -> None:
    kind = detect_kind(path.name)
    path.write_text(dump_payload(kind, entries), encoding="utf-8")
