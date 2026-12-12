"""Entry templates ported from astrbot_plugin_worldbook.

A template only defaults unset fields: the default template defines the base
values and every other template overrides the parts that differ.
"""

from __future__ import annotations

from enum import Enum
from typing import Any


class Template(str, Enum):
    DEFAULT = "default"
    COMMON = "common"
    RESIDENT = "resident"
    CHANCE = "chance"
    SCHEDULE = "schedule"
    USER = "user"
    GROUP = "group"

    @classmethod
    def values(cls) -> set[str]:
        return {e.value for e in cls}

    @classmethod
    def from_data(cls, data: dict) -> Template:
        """Resolve the template of an entry.

        Reads the current template field first, then the legacy __template_key
        field, and falls back to default.
        """
        raw = data.get("template") or data.get("__template_key") or cls.DEFAULT.value
        try:
            return cls(raw)
        except ValueError:
            raise ValueError(
                f"unknown template type template={raw}, "
                f"allowed: {', '.join(sorted(cls.values()))}"
            )

    def defaults(self) -> dict[str, Any]:
        base = {
            "priority": 50,
            "keywords": [],
            "cron": "",
            "duration": 180,
            "times": 5,
            "probability": 1,
        }

        overrides: dict[Template, dict[str, Any]] = {
            Template.DEFAULT: {},
            Template.COMMON: {},
            Template.RESIDENT: {
                "priority": 10,
                "keywords": [".*"],
                "duration": 0,
                "times": 0,
            },
            Template.CHANCE: {
                "priority": 30,
                "keywords": [".*"],
                "times": 1,
                "probability": 0.05,
            },
            Template.SCHEDULE: {
                "priority": 80,
                "cron": "0 0 * * *",
                "duration": 86400,
                "times": 1,
            },
            Template.GROUP: {
                "priority": 120,
                "keywords": [".*"],
                "duration": 0,
                "times": 0,
            },
            Template.USER: {
                "priority": 150,
                "keywords": [".*"],
                "duration": 0,
                "times": 0,
            },
        }

        result = dict(base)
        result.update(overrides.get(self, {}))
        return result
