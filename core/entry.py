"""LoreEntry: one worldbook entry plus its runtime activation state."""

from __future__ import annotations

import copy
import random
import re
import time
from datetime import date
from typing import Any

from .config import ConfigNode
from .cron import previous_fire_time
from .log import logger
from .template import Template


class LoreEntry(ConfigNode):
    """A worldbook entry.

    Activation is a four-gate decision (enabled -> scope -> trigger -> chance)
    followed by a separate consumption gate (enabled + active + scope), exactly
    like the original AstrBot plugin. All runtime state is memory only: a plugin
    reload starts every entry cold again.
    """

    name: str
    enabled: bool
    priority: int
    scope: list[str]
    keywords: list[str]
    probability: float
    cron: str
    holiday_filter: str
    content: str
    duration: int
    times: int

    def __init__(self, data: dict, *, clock=None):
        data.setdefault("cron", "")
        data.setdefault("holiday_filter", "ignore")

        super().__init__(data)
        self._template = Template.from_data(data)
        self._clock = clock or time.time

        # Activation instant; None means the entry is not in its active period.
        self._activated_at: float | None = None

        # Injections since activation; ``times`` caps it, 0 means unlimited.
        self._inject_count = 0

        # Open cron window start, None when the window has been consumed.
        self._cron_fired_at: float | None = None

        # Most recent scheduled instant already taken into account.
        self._cron_mark: float | None = None

        # A selected schedule stays in its own slot until explicit invalidation.
        self._pinned_schedule = False
        self._frozen_schedule_text: str | None = None

        # Compiled keyword regexes.
        self._compiled_patterns: list[re.Pattern] = []
        self._compile_patterns()

    def __deepcopy__(self, memo: dict[int, Any]) -> LoreEntry:
        """Copy data and runtime state but keep the injected clock.

        Session entries are deep copies of catalog entries. Copying the clock
        would freeze a test clock (and any other stateful clock) at the instant
        of the copy, so the clone shares the original callable instead.
        """
        clone = self.__class__.__new__(self.__class__)
        memo[id(self)] = clone
        state = {key: value for key, value in self.__dict__.items() if key != "_clock"}
        clone.__dict__.update(copy.deepcopy(state, memo))
        clone.__dict__["_clock"] = self._clock
        return clone

    @property
    def template(self) -> Template:
        return self._template

    @staticmethod
    def classify_kind(
        template: Template, duration: int, times: int, probability: float
    ) -> str:
        """Separate background, personal information and temporary events."""
        if template is Template.RESIDENT or (
            template.value in ("default", "common")
            and duration <= 0
            and times <= 0
            and probability >= 1.0
        ):
            return "fixed"
        if template is Template.GROUP:
            return "group"
        if template is Template.USER:
            return "user"
        if template is Template.SCHEDULE:
            return "schedule"
        if template is Template.CHANCE or probability < 1.0:
            return "random"
        return "normal"

    @property
    def kind(self) -> str:
        return self.classify_kind(
            self.template, self.duration, self.times, self.probability
        )

    @property
    def is_fixed_entry(self) -> bool:
        return self.kind == "fixed"

    def sort_key(self) -> tuple[int, int, str]:
        """Fixed entries ignore their retained compatibility priority."""
        return (
            (0, 0, self.name) if self.is_fixed_entry else (1, self.priority, self.name)
        )

    @property
    def in_system_zone(self) -> bool:
        """Scope stability is checked separately for each receiving session."""
        if self.template is Template.USER or "admin" in self.scope:
            return False
        return self.kind in ("fixed", "group", "schedule")

    def in_system_zone_for(self, *, session_id: str, group_id: str = "") -> bool:
        """A stable scope must grant access independently of the current sender."""
        if not self.in_system_zone:
            return False
        return (
            not self.scope
            or session_id in self.scope
            or bool(group_id and group_id in self.scope)
        )

    @property
    def in_schedule_zone(self) -> bool:
        """Whether the entry belongs to the scheduled stable block.

        Scheduled entries change on a cron window, not on every turn, so they
        get their own cache-friendly block right after the resident one.
        """
        return self.template is Template.SCHEDULE

    def to_dict(self) -> dict[str, Any]:
        """Serialise the persisted part of the entry (no runtime state)."""
        return {
            "template": self.template.value,
            "name": self.name,
            "enabled": self.enabled,
            "priority": self.priority,
            "scope": list(self.scope),
            "keywords": list(self.keywords),
            "probability": self.probability,
            "cron": self.cron,
            "holiday_filter": self.holiday_filter,
            "content": self.content,
            "duration": self.duration,
            "times": self.times,
        }

    def semantic_data(self) -> dict[str, Any]:
        """Data affecting activation/injection, excluding an unused fixed priority."""
        data = self.to_dict()
        if self.is_fixed_entry:
            data.pop("priority", None)
        return data

    def add_scope(self, scope: str) -> bool:
        scopes = list(self.scope)
        if scope in scopes:
            return False
        scopes.append(scope)
        self.scope = scopes
        return True

    def remove_scope(self, scope: str) -> bool:
        scopes = list(self.scope)
        if scope not in scopes:
            return False
        scopes.remove(scope)
        self.scope = scopes
        return True

    def set_keywords(self, keywords: list[str]) -> None:
        self.keywords = list(keywords)
        self._compile_patterns()

    def set_priority(self, priority: int) -> None:
        self.priority = priority

    # ------------------------------------------------------------------
    # Keyword matching
    # ------------------------------------------------------------------

    def _compile_patterns(self) -> None:
        self._compiled_patterns.clear()
        self.keywords = [k for k in self.keywords if k.strip()]

        for pattern in self.keywords:
            try:
                self._compiled_patterns.append(re.compile(pattern))
            except re.error as e:
                logger.warning(
                    f"[entry:{self.name}] invalid keyword regex: {pattern} ({e})"
                )

    def _match_keywords(self, text: str) -> bool:
        return any(p.search(text) for p in self._compiled_patterns)

    # ------------------------------------------------------------------
    # Runtime state
    # ------------------------------------------------------------------

    @property
    def active(self) -> bool:
        if self._activated_at is None:
            return False
        if self._pinned_schedule:
            return True

        now = self._clock()

        if self.duration > 0 and now > self._activated_at + self.duration:
            logger.debug(f"[entry:{self.name}] expired")
            return False

        if self.times > 0 and self._inject_count >= self.times:
            logger.debug(
                f"[entry:{self.name}] exhausted ({self._inject_count}/{self.times})"
            )
            return False

        return True

    @property
    def remaining_time(self) -> float:
        if self._activated_at is None:
            return 0
        if self._pinned_schedule or self.duration <= 0:
            return float("inf")
        return max(0.0, self._activated_at + self.duration - self._clock())

    @property
    def remaining_times(self) -> int | float:
        if self._activated_at is None:
            return 0
        if self._pinned_schedule or self.times <= 0:
            return float("inf")
        return max(0, self.times - self._inject_count)

    @property
    def enabled_keywords(self) -> bool:
        return bool(self._compiled_patterns)

    @property
    def enabled_cron(self) -> bool:
        if not self.enabled:
            return False
        return len(str(self.cron).split()) == 5

    def _refresh_cron_mark(self) -> None:
        """Advance the cron mark to the most recent scheduled instant.

        The original plugin opened the window from an APScheduler job. KiraAI has no
        scheduler, so the window is derived on demand. Keeping the mark separate
        from the window flag is what makes a consumed window stay closed until the
        next scheduled instant instead of reopening on the next message.
        """
        if not self.enabled_cron:
            return

        mark = previous_fire_time(str(self.cron))
        if mark is None:
            return

        if self._cron_mark is None or mark > self._cron_mark:
            self._cron_mark = mark
            self._cron_fired_at = mark

    @property
    def in_cron_window(self) -> bool:
        if not self.enabled_cron:
            return False

        self._refresh_cron_mark()

        if self._cron_fired_at is None:
            return False

        if self.duration <= 0:
            return True

        return self._clock() <= self._cron_fired_at + self.duration

    # ------------------------------------------------------------------
    # Activation decision
    # ------------------------------------------------------------------

    def _allow_scope(
        self,
        *,
        user_id: str,
        group_id: str,
        session_id: str,
        is_admin: bool,
    ) -> bool:
        """Scope gate. Empty scope means every session is allowed."""
        if not self.scope:
            return True

        for s in self.scope:
            if s == "admin" and is_admin:
                return True
            if s == user_id:
                return True
            if s == group_id:
                return True
            if s == session_id:
                return True
        return False

    def _has_text_token(self, text: str | None) -> bool:
        if not text:
            return False
        if not self.enabled_keywords:
            return False
        return self._match_keywords(text)

    def _satisfy_probability(self) -> bool:
        p = self.probability
        if p >= 1.0:
            return True
        if p <= 0.0:
            return False
        if random.random() < p:
            logger.debug(f"[{self.name}] chance gate passed")
            return True
        return False

    def _calendar_match(self) -> bool:
        if self.holiday_filter == "ignore":
            return True

        from .holidays import get_calendar

        return get_calendar().match_filter(self.holiday_filter, date.today())

    def check_activate(
        self,
        *,
        text: str,
        user_id: str,
        group_id: str,
        session_id: str,
        is_admin: bool,
    ) -> bool:
        """Decide whether the entry may enter the session for this message.

        A positive result only means the entry is attached to the session cache;
        it does not mean the entry is injected into this request.
        """
        # Gate 1: master switch
        if not self.enabled:
            return False

        # Gate 2: scope
        if not self._allow_scope(
            user_id=user_id,
            group_id=group_id,
            session_id=session_id,
            is_admin=is_admin,
        ):
            return False

        # Gate 3: at least one trigger path
        text_hit = self._has_text_token(text)
        cron_hit = self.in_cron_window
        if not text_hit and not cron_hit:
            return False

        # Holiday filter only applies to the cron path, evaluated when the window
        # is used so a window crossing midnight sees the new day.
        if cron_hit and not self._calendar_match():
            logger.debug(
                f"[entry:{self.name}] blocked by holiday filter ({self.holiday_filter})"
            )
            return False

        # Gate 4: chance
        if not self._satisfy_probability():
            return False

        # A cron window is consumed once; a text hit on the same message keeps it,
        # which is what lets a scheduled entry stay active for its duration.
        if cron_hit and not text_hit:
            self._cron_fired_at = None

        return True

    def allow_consume(
        self,
        *,
        user_id: str,
        group_id: str,
        session_id: str,
        is_admin: bool,
    ) -> bool:
        """Consumption gate: no keyword, chance or cron checks."""
        if not self.enabled:
            return False
        if not self.active:
            return False

        return self._allow_scope(
            user_id=user_id,
            group_id=group_id,
            session_id=session_id,
            is_admin=is_admin,
        )

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    def enter_session(self) -> None:
        """The only place where an entry becomes active."""
        self._activated_at = self._clock()

    @property
    def is_pinned_schedule(self) -> bool:
        return self._pinned_schedule

    @property
    def frozen_schedule_text(self) -> str | None:
        return self._frozen_schedule_text

    def copy_for_schedule_trigger(self) -> LoreEntry:
        """Start a session-local cron ledger, independent of catalog consumption."""
        candidate = copy.deepcopy(self)
        candidate._cron_mark = None
        return candidate

    def pin_schedule(self) -> None:
        """Retain the selected schedule independently of its trigger window."""
        self._pinned_schedule = True
        self.enter_session()

    def freeze_schedule_text(self, text: str) -> None:
        self._frozen_schedule_text = text

    def on_consume(self) -> None:
        self._inject_count += 1

    def on_cron_triggered(self) -> None:
        """Open a cron window manually (kept for the WebUI and tests)."""
        self._cron_fired_at = self._clock()

    # ------------------------------------------------------------------
    # Presentation helpers
    # ------------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """Persisted data plus live state, used by the WebUI."""
        data = self.to_dict()
        remaining_time = self.remaining_time
        remaining_times = self.remaining_times
        data.update(
            {
                "active": self.active,
                "activated_at": self._activated_at,
                "inject_count": self._inject_count,
                "remaining_time": None
                if remaining_time == float("inf")
                else round(remaining_time, 3),
                "remaining_times": None
                if remaining_times == float("inf")
                else remaining_times,
                "cron_window_open": self.in_cron_window,
                "system_zone": self.in_system_zone,
                "priority_active": not self.is_fixed_entry,
            }
        )
        return data
