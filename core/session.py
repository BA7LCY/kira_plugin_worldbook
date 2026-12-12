"""Per-session entry cache."""

from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import Any

from .config import PluginConfig
from .entry import LoreEntry
from .log import logger


class SessionCache:
    """Deep-copied non-schedule entries and one independent schedule per sid."""

    def __init__(self, cfg: PluginConfig):
        self.cfg = cfg
        self._data: dict[str, list[LoreEntry]] = {}
        self._scheduled: dict[str, LoreEntry] = {}
        self._schedule_triggers: dict[str, dict[str, LoreEntry]] = {}

    @staticmethod
    def group_id_for(session_id: str) -> str:
        parts = session_id.split(":", 2)
        return parts[2] if len(parts) == 3 and parts[1] == "gm" else ""

    def schedule_trigger_for(self, session_id: str, catalog: LoreEntry) -> LoreEntry:
        """Keep cron qualification independent for each receiving session."""
        triggers = self._schedule_triggers.setdefault(session_id, {})
        candidate = triggers.get(catalog.name)
        if candidate is None or candidate.semantic_data() != catalog.semantic_data():
            candidate = catalog.copy_for_schedule_trigger()
            triggers[catalog.name] = candidate
        return candidate

    def get_sorted_active(self, session_id: str) -> list[LoreEntry]:
        active = [e for e in self._data.get(session_id, []) if e.active]
        if active:
            self._data[session_id] = active
        else:
            self._data.pop(session_id, None)

        current = self._scheduled.get(session_id)
        result = active + ([current] if current is not None else [])
        result.sort(key=lambda e: e.sort_key())
        return result

    def attach(self, session_id: str, entries: list[LoreEntry]) -> None:
        """Reserve the schedule slot, then merge within non-schedule zones.

        Same-name replacement and lifetime refresh remain unchanged for regular
        entries. Fixed entries never compete by priority. Other entries compete
        only within their kind, so random events cannot remove background facts.
        """
        group_id = self.group_id_for(session_id)
        scheduled = [
            e
            for e in entries
            if e.in_schedule_zone
            and e.in_system_zone_for(session_id=session_id, group_id=group_id)
        ]
        regular = [e for e in entries if e not in scheduled]

        if scheduled:
            winner = min(scheduled, key=lambda e: (e.priority, e.name))
            current = self._scheduled.get(session_id)
            if current is None or current.name != winner.name:
                replacement = copy.deepcopy(winner)
                replacement.pin_schedule()
                self._scheduled[session_id] = replacement
                self._data[session_id] = [
                    e for e in self._data.get(session_id, []) if e.name != winner.name
                ]

        if not regular:
            return

        current = self._scheduled.get(session_id)
        if current is not None and any(e.name == current.name for e in regular):
            self._scheduled.pop(session_id, None)

        old = [
            e for e in self.get_sorted_active(session_id) if not e.is_pinned_schedule
        ]
        new = [copy.deepcopy(e) for e in regular]
        merged: dict[str, LoreEntry] = {e.name: e for e in old}
        merged.update({e.name: e for e in new})
        result = list(merged.values())

        if not self.cfg.allow_same_priority:
            fixed = [e for e in result if e.is_fixed_entry]
            new_names = {e.name for e in new}
            others = [e for e in old if e.name not in new_names] + new
            by_priority: dict[tuple[str, int], LoreEntry] = {}
            for entry in others:
                if not entry.is_fixed_entry:
                    by_priority[(entry.kind, entry.priority)] = entry
            result = fixed + list(by_priority.values())

        self._data[session_id] = result
        for entry in result:
            entry.enter_session()

        logger.debug(
            f"[session:{session_id}] attached {[e.name for e in new]}, "
            f"now active: {[e.name for e in result]}"
        )

    def remove(self, session_id: str, names: list[str]) -> list[str]:
        wanted = set(names)
        entries = self._data.get(session_id, [])
        removed = [e.name for e in entries if e.name in wanted]
        remaining = [e for e in entries if e.name not in wanted]
        if remaining:
            self._data[session_id] = remaining
        else:
            self._data.pop(session_id, None)
        current = self._scheduled.get(session_id)
        if current is not None and current.name in wanted:
            removed.append(current.name)
            self._scheduled.pop(session_id, None)
        return removed

    def purge(self, names: Iterable[str]) -> None:
        """Invalidate edited/deleted snapshots and their cron qualification."""
        wanted = list(set(names))
        session_ids = (
            set(self._data) | set(self._scheduled) | set(self._schedule_triggers)
        )
        for session_id in session_ids:
            self.remove(session_id, wanted)
            triggers = self._schedule_triggers.get(session_id, {})
            for name in wanted:
                triggers.pop(name, None)
            if not triggers:
                self._schedule_triggers.pop(session_id, None)

    def clear(self, session_id: str) -> bool:
        """Clear active entries without reopening an already consumed cron window."""
        had_entries = self._data.pop(session_id, None) is not None
        had_schedule = self._scheduled.pop(session_id, None) is not None
        return had_entries or had_schedule

    def clear_all(self) -> None:
        """Clear active slots but retain their consumed cron qualification."""
        self._data.clear()
        self._scheduled.clear()

    def snapshot(self) -> list[dict[str, Any]]:
        """Live sessions for the WebUI, including retained schedules."""
        out: list[dict[str, Any]] = []
        for sid in set(self._data) | set(self._scheduled):
            active = self.get_sorted_active(sid)
            if not active:
                continue
            out.append(
                {
                    "session_id": sid,
                    "entries": [e.snapshot() for e in active],
                }
            )
        out.sort(key=lambda item: item["session_id"])
        return out
