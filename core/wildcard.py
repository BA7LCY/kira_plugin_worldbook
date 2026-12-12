"""Template variable rendering for entry content."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from .log import logger

PATTERN = re.compile(r"\{(\w+)\}")

# Values used when a block lives in the cacheable system prompt. Dynamic
# values there would rewrite the prompt prefix every turn and destroy the
# provider prompt cache, so they are frozen to stable words instead.
FROZEN_TEXT = {
    "user_id": "当前用户",
    "user_name": "当前用户",
    "user": "当前用户",
    "time": "（时间见系统提醒）",
}


def format_user(name: str | None, user_id: str | None) -> str:
    if name and user_id:
        return f"{name}({user_id})"
    return name or user_id or ""


class ResolveView:
    """Attributes visible to entry templates."""

    def __init__(
        self,
        *,
        entry_name: str,
        user_id: str,
        user_name: str,
        group_id: str = "",
    ):
        self.entry_name = entry_name
        self.user_id = user_id
        self.user_name = user_name
        self.group_id = group_id
        self.user = format_user(user_name, user_id)

    @property
    def time(self) -> str:
        return datetime.now().strftime("%H:%M:%S")


class WildcardResolver:
    """Replace ``{name}`` placeholders; unknown names stay untouched."""

    def __init__(self, pattern: re.Pattern[str] | None = None):
        self._pattern = pattern or PATTERN
        self._providers: dict[str, Callable[[ResolveView], Any]] = {}

    def register(self, name: str, provider: Callable[[ResolveView], Any]) -> None:
        self._providers[name] = provider

    def _builtin_providers(self) -> None:
        self.register("user_id", lambda view: view.user_id)
        self.register("user_name", lambda view: view.user_name)
        self.register("user", lambda view: view.user)
        self.register("group_id", lambda view: view.group_id)
        self.register("time", lambda view: view.time)

    def render(
        self,
        entry: Any,
        *,
        user_id: str = "",
        user_name: str = "",
        group_id: str = "",
        freeze: bool = False,
    ) -> str:
        view = ResolveView(
            entry_name=getattr(entry, "name", ""),
            user_id=user_id,
            user_name=user_name,
            group_id=group_id,
        )

        def replace(match: re.Match[str]) -> str:
            key = match.group(1)
            if freeze and key in FROZEN_TEXT:
                return FROZEN_TEXT[key]
            provider = self._providers.get(key)
            if provider is not None:
                try:
                    value = provider(view)
                    return "" if value is None else str(value)
                except Exception as e:  # noqa: BLE001 - fall back to the raw token
                    logger.warning(f"[wildcard] provider {key} failed: {e}")
                    return match.group(0)
            if hasattr(view, key):
                return str(getattr(view, key))
            return match.group(0)

        return self._pattern.sub(replace, str(entry.content))


def create_resolver() -> WildcardResolver:
    resolver = WildcardResolver()
    resolver._builtin_providers()
    return resolver


__all__ = [
    "FROZEN_TEXT",
    "ResolveView",
    "WildcardResolver",
    "create_resolver",
    "format_user",
]
