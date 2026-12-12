"""Typed configuration nodes and runtime settings."""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from pathlib import Path
from types import MappingProxyType, UnionType
from typing import Any, ClassVar, Union, get_args, get_origin, get_type_hints

from .log import logger


class ConfigNode:
    """Turn a plain dict into a typed node.

    Rules carried over from the original plugin:
    - the schema comes from the class annotations
    - declared fields read and write through to the backing dict
    - undeclared and underscore fields only live on the object
    """

    _SCHEMA_CACHE: ClassVar[dict[type, dict[str, type]]] = {}
    _FIELDS_CACHE: ClassVar[dict[type, set[str]]] = {}

    @classmethod
    def _schema(cls) -> dict[str, type]:
        return cls._SCHEMA_CACHE.setdefault(cls, get_type_hints(cls))

    @classmethod
    def _fields(cls) -> set[str]:
        return cls._FIELDS_CACHE.setdefault(
            cls, {k for k in cls._schema() if not k.startswith("_")}
        )

    @staticmethod
    def _is_optional(tp: type) -> bool:
        if get_origin(tp) in (Union, UnionType):
            return type(None) in get_args(tp)
        return False

    def __init__(self, data: MutableMapping[str, Any]):
        object.__setattr__(self, "_data", data)
        object.__setattr__(self, "_children", {})
        for key, tp in self._schema().items():
            if key.startswith("_"):
                continue
            if key in data:
                continue
            if hasattr(self.__class__, key):
                continue
            if self._is_optional(tp):
                continue
            logger.warning(f"[config:{self.__class__.__name__}] missing field: {key}")

    def __getattr__(self, key: str) -> Any:
        if key in self._fields():
            value = self._data.get(key)
            tp = self._schema().get(key)
            if isinstance(tp, type) and issubclass(tp, ConfigNode):
                children: dict[str, ConfigNode] = self.__dict__["_children"]
                if key not in children:
                    if not isinstance(value, MutableMapping):
                        raise TypeError(
                            f"[config:{self.__class__.__name__}] "
                            f"field {key} expects dict, got {type(value).__name__}"
                        )
                    children[key] = tp(value)
                return children[key]
            return value

        if key in self.__dict__:
            return self.__dict__[key]

        raise AttributeError(key)

    def __setattr__(self, key: str, value: Any) -> None:
        if key in self._fields():
            self._data[key] = value
            return
        object.__setattr__(self, key, value)

    def raw_data(self) -> Mapping[str, Any]:
        """Read-only view of the backing dict."""
        return MappingProxyType(self._data)


DEFAULT_MAX_INJECT_COUNT = 6
DEFAULT_ALLOW_SAME_PRIORITY = True
DEFAULT_ALLOW_LLM_WRITE = False


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(value, (int, float)):
        return bool(value)
    return default


class PluginConfig:
    """Settings resolved from the plugin config file plus data locations."""

    def __init__(
        self,
        cfg: Mapping[str, Any] | None,
        *,
        data_dir: Path,
        plugin_dir: Path,
    ) -> None:
        cfg = cfg or {}
        self.max_inject_count = max(
            0, _as_int(cfg.get("max_inject_count"), DEFAULT_MAX_INJECT_COUNT)
        )
        self.allow_same_priority = _as_bool(
            cfg.get("allow_same_priority"), DEFAULT_ALLOW_SAME_PRIORITY
        )
        self.allow_llm_write = _as_bool(
            cfg.get("allow_llm_write"), DEFAULT_ALLOW_LLM_WRITE
        )
        self.data_dir = Path(data_dir)
        self.plugin_dir = Path(plugin_dir)

    @property
    def entries_path(self) -> Path:
        return self.data_dir / "entries.json"

    @property
    def holidays_dir(self) -> Path:
        return self.data_dir / "holidays"

    @property
    def default_lorefile(self) -> Path:
        return self.plugin_dir / "default_lorebook.yaml"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.holidays_dir.mkdir(parents=True, exist_ok=True)
