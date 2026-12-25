"""Injection engine: decide which entries fire and build the prompt block."""

from __future__ import annotations

from dataclasses import dataclass

from .config import PluginConfig
from .entry import LoreEntry
from .log import logger
from .lorebook import Lorebook
from .session import SessionCache
from .wildcard import WildcardResolver


@dataclass(frozen=True)
class RenderedSection:
    """One injected entry, tagged with the zone it belongs to.

    ``system`` sections land in the cacheable system prompt, the others are
    appended to the framework ``<system_reminder>`` block of the latest user
    message because their content changes while the chat goes on.
    """

    name: str
    text: str
    system: bool
    schedule: bool = False


@dataclass(frozen=True)
class TriggerContext:
    """One message identity used by the activation and scope gates.

    A debounced batch can carry several trigger messages. Each context keeps
    its own text, sender and group so a keyword or user scope from one message
    is never borrowed by another.
    """

    text: str
    user_id: str
    group_id: str
    user_name: str = ""
    is_admin: bool = False


class WorldbookEngine:
    """Port of the original ``_decide_entries`` / ``_consume_entries`` pair."""

    def __init__(
        self,
        cfg: PluginConfig,
        lorebook: Lorebook,
        sessions: SessionCache,
        resolver: WildcardResolver,
    ):
        self.cfg = cfg
        self.lorebook = lorebook
        self.sessions = sessions
        self.resolver = resolver

    def decide(
        self,
        *,
        session_id: str,
        text: str,
        user_id: str,
        group_id: str,
        is_admin: bool,
    ) -> list[LoreEntry]:
        """First pass for a single legacy trigger message."""
        return self.decide_contexts(
            session_id=session_id,
            contexts=[
                TriggerContext(
                    text=text,
                    user_id=user_id,
                    group_id=group_id,
                    is_admin=is_admin,
                )
            ],
        )

    def decide_contexts(
        self,
        *,
        session_id: str,
        contexts: list[TriggerContext],
    ) -> list[LoreEntry]:
        """First pass: activate an entry when any trigger context qualifies.

        Contexts are evaluated in trigger order. An entry is attached at most
        once, even when several trigger messages match it.
        """
        contexts = self._normalized_contexts(session_id, contexts)
        if not contexts:
            return []

        candidates: list[LoreEntry] = []
        for entry in self.lorebook.entries:
            if not entry.enabled:
                continue
            candidate = (
                self.sessions.schedule_trigger_for(session_id, entry)
                if entry.in_schedule_zone or entry.enabled_cron
                else entry
            )
            if any(
                candidate.check_activate(
                    text=context.text,
                    user_id=context.user_id,
                    group_id=context.group_id,
                    session_id=session_id,
                    is_admin=context.is_admin,
                )
                for context in contexts
            ):
                candidates.append(candidate)

        if not candidates:
            return []

        logger.debug(
            f"[worldbook] triggered for {session_id}: {[e.name for e in candidates]}"
        )
        self.sessions.attach(session_id, candidates)
        return candidates

    def consume(
        self,
        *,
        session_id: str,
        user_id: str,
        group_id: str,
        user_name: str = "",
        is_admin: bool = False,
    ) -> list[RenderedSection]:
        """Inject active entries for one legacy sender context."""
        return self.consume_contexts(
            session_id=session_id,
            contexts=[
                TriggerContext(
                    text="",
                    user_id=user_id,
                    group_id=group_id,
                    user_name=user_name,
                    is_admin=is_admin,
                )
            ],
        )

    def consume_contexts(
        self,
        *,
        session_id: str,
        contexts: list[TriggerContext],
    ) -> list[RenderedSection]:
        """Inject active entries using any matching trigger context.

        Scope is checked independently for every context. The first matching
        context supplies the render identity, and each entry is counted once
        per request even when several contexts match it.
        """
        contexts = self._normalized_contexts(session_id, contexts)
        if not contexts:
            return []

        group_id = contexts[0].group_id
        entries = self.sessions.get_sorted_active(session_id)
        fixed: list[LoreEntry] = []
        groups: list[LoreEntry] = []
        free_dynamic: list[LoreEntry] = []
        dynamic_schedules: list[LoreEntry] = []
        random_events: list[LoreEntry] = []
        scheduled: list[LoreEntry] = []
        systems: dict[str, bool] = {}
        render_contexts: dict[str, TriggerContext] = {}
        stale: list[str] = []
        scopes = [
            {
                "user_id": context.user_id,
                "group_id": context.group_id,
                "session_id": session_id,
                "is_admin": context.is_admin,
            }
            for context in contexts
        ]

        for entry in entries:
            catalog = self.lorebook.get(entry.name)
            if catalog is None or not catalog.enabled:
                stale.append(entry.name)
                continue

            system = entry.in_system_zone_for(
                session_id=session_id, group_id=group_id
            ) and catalog.in_system_zone_for(session_id=session_id, group_id=group_id)
            if entry.is_pinned_schedule and (
                not catalog.in_schedule_zone or not system
            ):
                stale.append(entry.name)
                continue

            # Check both copies: old snapshots must never retain a changed grant.
            matching = [
                context
                for context, scope in zip(contexts, scopes)
                if catalog._allow_scope(**scope) and entry.allow_consume(**scope)
            ]
            if not matching:
                continue
            systems[entry.name] = system
            render_contexts[entry.name] = matching[0]
            if entry.is_pinned_schedule:
                scheduled.append(entry)
            elif system and entry.kind == "fixed":
                fixed.append(entry)
            elif system and entry.kind == "group":
                groups.append(entry)
            elif entry.kind == "schedule":
                dynamic_schedules.append(entry)
            elif entry.kind == "random":
                random_events.append(entry)
            else:
                free_dynamic.append(entry)

        if stale:
            self.sessions.remove(session_id, stale)

        fixed.sort(key=lambda e: e.name)
        groups.sort(key=lambda e: (e.priority, e.name))
        free_order = {"fixed": 0, "group": 1, "user": 2, "normal": 3}
        free_dynamic.sort(
            key=lambda e: (
                free_order[e.kind],
                0 if e.is_fixed_entry else e.priority,
                e.name,
            )
        )
        dynamic_schedules.sort(key=lambda e: (e.priority, e.name))
        random_events.sort(key=lambda e: (e.priority, e.name))

        # The retained stable schedule reserves its slot before temporary events.
        limit = self.cfg.max_inject_count
        if limit > 0:
            remaining = max(0, limit - len(scheduled))
            dynamic_schedules = dynamic_schedules[:remaining]
            remaining -= len(dynamic_schedules)
            random_events = random_events[:remaining]

        selected = (
            fixed
            + groups
            + free_dynamic
            + dynamic_schedules
            + random_events
            + scheduled
        )
        return [
            self._render_section(
                entry,
                system=systems[entry.name],
                user_id=render_contexts[entry.name].user_id,
                user_name=render_contexts[entry.name].user_name,
                group_id=render_contexts[entry.name].group_id,
            )
            for entry in selected
        ]

    def _normalized_contexts(
        self, session_id: str, contexts: list[TriggerContext]
    ) -> list[TriggerContext]:
        """Fill the session group when a trigger message has no group object."""
        fallback_group = self.sessions.group_id_for(session_id)
        normalized: list[TriggerContext] = []
        for context in contexts:
            if context.group_id:
                normalized.append(context)
                continue
            normalized.append(
                TriggerContext(
                    text=context.text,
                    user_id=context.user_id,
                    group_id=fallback_group,
                    user_name=context.user_name,
                    is_admin=context.is_admin,
                )
            )
        return normalized

    def _render_section(
        self,
        entry: LoreEntry,
        *,
        system: bool,
        user_id: str,
        user_name: str,
        group_id: str,
    ) -> RenderedSection:
        text = entry.frozen_schedule_text if entry.is_pinned_schedule else None
        if text is None:
            rendered = self.resolver.render(
                entry,
                user_id=user_id,
                user_name=user_name,
                group_id=group_id,
                freeze=system,
            )
            text = f"## [{entry.name}]\n{rendered}"
            if entry.is_pinned_schedule:
                entry.freeze_schedule_text(text)
        entry.on_consume()
        return RenderedSection(
            name=entry.name,
            text=text,
            system=system,
            schedule=entry.in_schedule_zone and system,
        )

    @staticmethod
    def build_block(sections: list[RenderedSection] | list[str]) -> str:
        """Join sections the way the original plugin appended them."""
        if not sections:
            return ""
        parts = [
            item.text if isinstance(item, RenderedSection) else str(item)
            for item in sections
        ]
        return "\n\n" + "\n\n".join(parts) + "\n\n"


__all__ = ["RenderedSection", "TriggerContext", "WorldbookEngine"]
