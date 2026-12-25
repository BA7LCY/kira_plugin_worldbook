"""KiraAI worldbook plugin.

Port of ``astrbot_plugin_worldbook`` (author: 饰乐, AGPL-3.0) onto KiraAI.

What the port keeps:

- the entry model, templates, keyword regexes, scope, probability, cron windows,
  duration/times budgets and the two pass decide/consume flow
- per session entry cache with the "re-trigger refreshes every entry" behaviour
- runtime counters are memory only and reset when the plugin reloads

What changed because the host differs:

- stable entries (resident or group templates, and entries that never expire)
  are appended to the system prompt, where the prefix stays cacheable; entries
  that come and go are appended to the framework ``<system_reminder>`` block
  with ``persist=False`` instead of rewriting the system prompt every turn
- no chat commands: entries are managed from the plugin WebUI
- scheduled entries derive their window from croniter instead of owning timers
- entry definitions live in ``data/plugin_data/<plugin_id>/entries.json``
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from core.chat.message_utils import KiraMessageBatchEvent
from core.plugin import BasePlugin, PageMenu, PluginPage, Priority, logger, on, register
from core.prompt_manager import Prompt
from core.provider import LLMRequest

from .core.config import PluginConfig
from .core.cron import CRONITER_AVAILABLE, is_valid_cron
from .core.engine import TriggerContext, WorldbookEngine
from .core.holidays import HolidayCalendar, set_calendar
from .core.lorebook import HOLIDAY_FILTERS, Lorebook
from .core.lorefile import LoreFileError, detect_kind, dump_payload, load_payload
from .core.session import SessionCache
from .core.store import EntryStore
from .core.template import Template
from .core.wildcard import create_resolver

try:  # pragma: no cover - FastAPI is always present inside KiraAI
    from fastapi import HTTPException
except Exception:  # noqa: BLE001  # pragma: no cover

    class HTTPException(Exception):
        def __init__(self, status_code: int = 400, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail


VERSION = "1.0.4"

PLUGIN_ID = "kira_plugin_worldbook"

TOOL_NAME = "worldbook_add_entry"

# ``LLMRequest.assemble_prompt`` moves every system prompt named in its dynamic
# name list into the ``<system_reminder>`` block. Reusing one of those names is
# the supported way to land there; the block is inserted right after the real
# ``time`` prompt so the original order stays readable.
# The host relocates prompts whose name is in DYNAMIC_PROMPT_NAMES into the
# <system_reminder> block of the latest user message. Reusing the "time" name
# puts the changing entries inside that very block, right after the clock, so
# the system prompt stays byte-identical between turns.
DYNAMIC_SLOT_NAME = "time"

# Stable system blocks. They are inserted before the host clock, in this order:
# resident/permanent entries first, then scheduled entries.
SYSTEM_BLOCK_NAME = "worldbook_system"
SCHEDULE_BLOCK_NAME = "worldbook_schedule"

# Attribute set on the request so every agent step after the first one skips the
# hook: the prompt is assembled once per run, later steps would only re-roll
# chances and inflate the injection counter.
INJECT_MARK = "_worldbook_injected"

COMMON_TEMPLATES = ("default", "common")

ADD_ENTRY_DESCRIPTION = (
    "Add a worldbook entry to the current session's lore library. "
    + "The entry is injected into later model requests when its trigger "
    + "matches or when its schedule window is open. "
    + "Use short, descriptive names."
)

ADD_ENTRY_PARAMS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {
            "type": "string",
            "description": "Entry name, at most 10 characters.",
        },
        "content": {
            "type": "string",
            "description": (
                "Entry body. Placeholders {user}, {user_id}, {user_name}, "
                "{time} and {entry_name} are replaced at injection time."
            ),
        },
        "template": {
            "type": "string",
            "enum": ["common", "resident", "chance", "schedule", "user", "group"],
            "description": "Preset deciding defaults for triggers, duration and chance.",
        },
        "keywords": {
            "type": "string",
            "description": (
                "Trigger words or regular expressions separated by comma, "
                "newline or space. Defaults to the entry name."
            ),
        },
        "cron": {
            "type": "string",
            "description": "Five field cron expression, only used by the schedule template.",
        },
        "probability": {
            "type": "number",
            "description": "Trigger chance between 0 and 1, only used by the chance template.",
        },
        "target_id": {
            "type": "string",
            "description": "User id or group id, only used by the user/group templates.",
        },
    },
    "required": ["name", "content"],
    "additionalProperties": False,
}


def _template_defaults() -> dict[str, dict[str, Any]]:
    """Template presets as plain data, so the WebUI can show the same numbers."""
    out: dict[str, dict[str, Any]] = {}
    for name in sorted(Template.values()):
        out[name] = dict(Template(name).defaults())
    return out


def split_keywords(raw: str) -> list[str]:
    """Split a free form keyword string the way the original tool did."""
    text = (raw or "").replace("\uff0c", ",").replace("\n", ",").replace(" ", ",")
    seen: list[str] = []
    for part in text.split(","):
        part = part.strip()
        if part and part not in seen:
            seen.append(part)
    return seen[:8]


class WorldbookPlugin(BasePlugin):
    """Worldbook entries injected into the latest user message."""

    def __init__(self, ctx, cfg: dict):
        super().__init__(ctx, cfg)
        self._raw_cfg = cfg or {}
        self.plugin_dir = Path(__file__).resolve().parent

        self.cfg: PluginConfig | None = None
        self.lorebook: Lorebook | None = None
        self.sessions: SessionCache | None = None
        self.engine: WorldbookEngine | None = None
        self.calendar: HolidayCalendar | None = None
        self.resolver = create_resolver()

        self._ready = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        self._ready = False

        data_dir = self.ctx.get_plugin_data_dir()
        self.cfg = PluginConfig(
            self._raw_cfg, data_dir=data_dir, plugin_dir=self.plugin_dir
        )
        self.cfg.ensure_dirs()

        self.calendar = HolidayCalendar(self.cfg.holidays_dir)
        set_calendar(self.calendar)

        store = EntryStore(
            self.cfg.entries_path, default_lorefile=self.cfg.default_lorefile
        )
        self.lorebook = Lorebook(self.cfg, store)
        self.lorebook.initialize()

        self.sessions = SessionCache(self.cfg)
        self.engine = WorldbookEngine(
            self.cfg, self.lorebook, self.sessions, self.resolver
        )

        self._ready = True
        logger.info(
            f"[worldbook] ready with {len(self.lorebook)} entries, "
            f"data dir {self.cfg.data_dir}"
        )

    async def terminate(self) -> None:
        self._ready = False
        logger.debug("[worldbook] terminated")

    # ------------------------------------------------------------------
    # Injection
    # ------------------------------------------------------------------

    @on.llm_request(priority=Priority.HIGH)
    async def on_llm_request(
        self,
        event: KiraMessageBatchEvent,
        req: LLMRequest,
        *_args: Any,
        **_kwargs: Any,
    ) -> None:
        if not self._ready or self.engine is None:
            return

        self._apply_tool_visibility(req)

        if getattr(req, INJECT_MARK, False):
            return
        setattr(req, INJECT_MARK, True)

        try:
            self._inject(event, req)
        except Exception as e:  # noqa: BLE001 - never break the chat
            logger.error(f"[worldbook] injection failed: {e}")

    def _apply_tool_visibility(self, req: LLMRequest) -> None:
        """Leave the write tool out of the model-visible tool list when disabled.

        ``ToolManager.build_tool_set`` returns a request-local copy, so removing
        the tool here affects only this request; the next request is built from
        the global registry again. ``LLMRequest.tools`` and ``tool_choice`` are
        derived from ``tool_set`` when the request is created, so both are
        refreshed to keep the schema list consistent with the removal.
        """
        if self.cfg is None or self.cfg.allow_llm_write:
            return

        tool_set = getattr(req, "tool_set", None)
        if tool_set is not None and TOOL_NAME in tool_set:
            tool_set.remove(TOOL_NAME)

        if not isinstance(getattr(req, "tools", None), list):
            return

        if tool_set is not None:
            req.tools = tool_set.to_list()
        else:
            req.tools = [
                item
                for item in req.tools
                if not (
                    isinstance(item, dict)
                    and (item.get("function") or {}).get("name") == TOOL_NAME
                )
            ]
        if not req.tools:
            req.tool_choice = "none"

    def _inject(self, event: KiraMessageBatchEvent, req: LLMRequest) -> None:
        contexts = self._trigger_contexts(event)
        consume_contexts = contexts or [self._fallback_context(event)]

        # Notice/tool-result turns can reach the LLM with an empty rendered
        # message. With no trigger metadata, the legacy last-message (or batch
        # text) context still consumes already active entries, otherwise the
        # stable system prefix disappears and the next request loses its
        # cacheable prefix. When trigger metadata exists but resolves to no
        # batch message, activation sees no context so no new entry is invented,
        # while consumption still uses the legacy fallback: silent, subagent and
        # retry batches with empty or unresolved IDs must not drop entries that
        # were already active.

        assert self.engine is not None

        session_id = self._session_id(event)

        self.engine.decide_contexts(
            session_id=session_id,
            contexts=contexts,
        )

        sections = self.engine.consume_contexts(
            session_id=session_id,
            contexts=consume_contexts,
        )
        if not sections:
            return

        resident = [s for s in sections if s.system and not s.schedule]
        scheduled = [s for s in sections if s.system and s.schedule]
        moving = [s for s in sections if not s.system]

        # persist=False keeps every block out of the stored history: they belong
        # to this request only. Insert the resident block first: both stable
        # blocks go right before the host clock, so this order also holds when
        # the host keeps its dynamic prompts inline.
        if resident:
            self._attach_stable(
                req,
                Prompt(
                    self.engine.build_block(resident),
                    name=SYSTEM_BLOCK_NAME,
                    source=PLUGIN_ID,
                    persist=False,
                    end="",
                ),
            )
        if scheduled:
            self._attach_stable(
                req,
                Prompt(
                    self.engine.build_block(scheduled),
                    name=SCHEDULE_BLOCK_NAME,
                    source=PLUGIN_ID,
                    persist=False,
                    end="",
                ),
            )

        if moving:
            dynamic = Prompt(
                self.engine.build_block(moving),
                name=DYNAMIC_SLOT_NAME,
                source=PLUGIN_ID,
                persist=False,
                end="",
            )
            self._attach_dynamic(req, dynamic)

    @staticmethod
    def _attach_stable(req: LLMRequest, prompt: Prompt) -> bool:
        """Insert the stable block ahead of the host's moving clock.

        The request list is rendered before ``LLMRequest.assemble_prompt``
        relocates every prompt named in ``DYNAMIC_PROMPT_NAMES``. Appending
        would place the stable block after ``time`` in that raw list, so insert
        it before the clock and keep it in the cacheable prefix even when the
        host keeps dynamic prompts inline.
        """
        prompts = getattr(req, "system_prompt", None)
        if prompts is None:
            return False
        for index, item in enumerate(prompts):
            if getattr(item, "name", "") == DYNAMIC_SLOT_NAME:
                prompts.insert(index, prompt)
                return True
        prompts.append(prompt)
        return True

    @staticmethod
    def _attach_dynamic(req: LLMRequest, prompt: Prompt) -> bool:
        """Place the moving block inside the framework ``<system_reminder>`` area.

        ``LLMRequest.assemble_prompt`` relocates every system prompt named in
        ``DYNAMIC_PROMPT_NAMES`` into that block, so reusing one of those names
        is the only supported way to land there.
        """
        prompts = getattr(req, "system_prompt", None)
        if prompts is None:
            return False

        index = None
        for i, item in enumerate(prompts):
            if getattr(item, "name", "") == DYNAMIC_SLOT_NAME:
                index = i

        # Appending is enough when the host did not add its own clock: relocation
        # is decided by the prompt name, not by its position.
        if index is None:
            prompts.append(prompt)
            return True

        prompts.insert(index + 1, prompt)
        return True

    @staticmethod
    def _trigger_message_ids(
        event: KiraMessageBatchEvent,
    ) -> list[str] | None:
        """Read trigger IDs, or return None when the event has no metadata.

        The flat keys are the public contract. The nested ``multi_decision``
        mapping is accepted so an early integration can scope its metadata
        without claiming the top-level key. A missing key keeps the legacy
        fallback; a present but empty or malformed value yields an empty list
        and must not revive the last message as a trigger.
        """
        extra = getattr(event, "extra", None)
        if not isinstance(extra, dict):
            return None

        missing = object()
        value = extra.get("trigger_message_ids", missing)
        if value is missing:
            value = extra.get("trigger_message_id", missing)
        if value is missing:
            nested = extra.get("multi_decision")
            if isinstance(nested, dict):
                value = nested.get("trigger_message_ids", missing)
                if value is missing:
                    value = nested.get("trigger_message_id", missing)
        if value is missing:
            return None
        if value is None:
            return []
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            raw_ids = [value]
        elif isinstance(value, (list, tuple)):
            raw_ids = list(value)
        else:
            return []
        ids: list[str] = []
        for raw in raw_ids:
            if raw is None or isinstance(raw, bool):
                continue
            message_id = str(raw)
            if message_id:
                ids.append(message_id)
        return ids

    @classmethod
    def _trigger_contexts(cls, event: KiraMessageBatchEvent) -> list[TriggerContext]:
        """Resolve the batch messages that triggered this decision.

        IDs are matched against ``event.messages`` in the order supplied, and
        duplicate IDs are kept. Trigger messages are not assumed to be the
        last message in the batch. With no metadata, the 1.0.2 last-message
        behavior is preserved. With metadata that resolves to nothing, an
        empty list is returned so no older batch message becomes a trigger for
        activation; callers may still consume active entries with the legacy
        fallback context.
        """
        ids = cls._trigger_message_ids(event)
        messages = getattr(event, "messages", None) or []
        if ids is None:
            return [cls._fallback_context(event)]

        by_id: dict[str, Any] = {}
        for message in messages:
            message_id = getattr(message, "message_id", None)
            if message_id is None:
                continue
            key = str(message_id)
            if key and key not in by_id:
                by_id[key] = message

        contexts: list[TriggerContext] = []
        for message_id in ids:
            message = by_id.get(message_id)
            if message is not None:
                contexts.append(cls._context_from_message(message))
        return contexts

    @staticmethod
    def _context_from_message(message: Any) -> TriggerContext:
        sender = getattr(message, "sender", None)
        user_id = str(getattr(sender, "user_id", "") or "")
        user_name = str(getattr(sender, "nickname", "") or "") or str(
            getattr(sender, "group_nickname", "") or ""
        )
        group = getattr(message, "group", None)
        group_id = (
            str(getattr(group, "group_id", "") or "") if group is not None else ""
        )
        # KiraAI has no chat level administrator role. The builtin WebUI chat
        # adapter signs its user in as "admin", so that is the only identity the
        # legacy "admin" scope can resolve to.
        return TriggerContext(
            text=str(getattr(message, "message_str", "") or "").strip(),
            user_id=user_id,
            group_id=group_id,
            user_name=user_name,
            is_admin=user_id == "admin",
        )

    @staticmethod
    def _batch_context(event: KiraMessageBatchEvent) -> TriggerContext:
        return TriggerContext(
            text=str(getattr(event, "message_str", "") or "").strip(),
            user_id="",
            group_id="",
        )

    @classmethod
    def _fallback_context(cls, event: KiraMessageBatchEvent) -> TriggerContext:
        """Return the legacy last-message (or batch text) context."""
        messages = getattr(event, "messages", None) or []
        if messages:
            return cls._context_from_message(messages[-1])
        return cls._batch_context(event)

    @classmethod
    def _message_text(cls, event: KiraMessageBatchEvent) -> str:
        """Return the rendered text of the legacy last-message fallback.

        Buffered batches can contain earlier messages that were not addressed
        to the bot. Without trigger metadata, only the last message is used,
        matching the 1.0.2 behavior. When multi-decision supplies trigger
        message IDs in ``event.extra``, ``_trigger_contexts`` resolves those
        messages instead.

        KiraMessageBatchEvent.message_str exists on the dataclass but the host
        never fills it; only each KiraIMMessage in event.messages gets a
        rendered message_str in the prepare stage. Keep the batch attribute as
        a fallback only when the batch carries no messages at all. An empty
        last message stays empty instead of falling back to older history.
        """
        messages = getattr(event, "messages", None) or []
        if not messages:
            return str(getattr(event, "message_str", "") or "").strip()
        return cls._context_from_message(messages[-1]).text

    @staticmethod
    def _session_id(event: KiraMessageBatchEvent) -> str:
        sid = getattr(event, "sid", "")
        if sid:
            return str(sid)

        session = getattr(event, "session", None)
        adapter = getattr(getattr(session, "adapter_name", ""), "strip", lambda: "")()
        session_type = getattr(session, "session_type", "")
        raw_id = getattr(session, "session_id", "")
        return f"{adapter}:{session_type}:{raw_id}"

    @classmethod
    def _sender(cls, event: KiraMessageBatchEvent) -> tuple[str, str, str]:
        """Return the legacy last-message sender tuple."""
        messages = getattr(event, "messages", None) or []
        if not messages:
            return "", "", ""
        context = cls._context_from_message(messages[-1])
        return context.user_id, context.user_name, context.group_id

    # ------------------------------------------------------------------
    # LLM tool (disabled unless allow_llm_write is on)
    # ------------------------------------------------------------------

    @register.tool(
        name="worldbook_add_entry",
        description=ADD_ENTRY_DESCRIPTION,
        params=ADD_ENTRY_PARAMS,
    )
    async def worldbook_add_entry(
        self,
        event: KiraMessageBatchEvent,
        name: str,
        content: str,
        template: str = "common",
        keywords: str = "",
        cron: str = "",
        probability: float = 1.0,
        target_id: str = "",
    ) -> str:
        if not self._ready or self.cfg is None or self.lorebook is None:
            return "Worldbook entry add failed: plugin is not ready."

        if not self.cfg.allow_llm_write:
            return (
                "Worldbook entry add skipped: the model is not allowed to write "
                "entries. Enable it in the Worldbook plugin settings first."
            )

        name = str(name or "").strip()
        content = str(content or "").strip()
        if not name:
            return "Worldbook entry add failed: name is required."
        if len(name) > 10:
            return (
                "Worldbook entry add failed: name must be no more than 10 characters."
            )
        if not content:
            return "Worldbook entry add failed: content is required."
        if self.lorebook.get(name) is not None:
            return f"Worldbook entry add failed: entry already exists: {name}"

        template = str(template or "common").strip().lower()
        if template in COMMON_TEMPLATES:
            template = "common"

        try:
            tmpl = Template.from_data({"template": template})
        except ValueError:
            allowed = ", ".join(sorted(Template.values()))
            return f"Worldbook entry add failed: unknown template, allowed: {allowed}"

        entry_data: dict[str, Any] = dict(tmpl.defaults())
        entry_data["template"] = template
        entry_data["name"] = name
        entry_data["content"] = content

        parsed_keywords = split_keywords(keywords)
        if template in COMMON_TEMPLATES:
            entry_data["keywords"] = parsed_keywords or [name]
        elif parsed_keywords:
            entry_data["keywords"] = parsed_keywords

        if template == "schedule" and cron:
            if not is_valid_cron(cron):
                return f"Worldbook entry add failed: invalid cron expression: {cron}"
            entry_data["cron"] = cron

        if template == "chance":
            entry_data["probability"] = min(1.0, max(0.0, float(probability)))

        if template in ("user", "group") and target_id:
            entry_data["scope"] = [str(target_id).strip()]

        try:
            added = self.lorebook.add_entries([entry_data])
        except ValueError as e:
            return f"Worldbook entry add failed: {e}"

        if not added:
            return f"Worldbook entry add failed: entry was not created: {name}"

        return f"Worldbook entry added: {name} (template={template})"

    # ------------------------------------------------------------------
    # WebUI page
    # ------------------------------------------------------------------

    @register.page(
        "/dashboard",
        auth=True,
        menu=PageMenu(
            label={"zh": "世界书", "en": "Worldbook"},
            icon="Notebook",
            order=88,
        ),
    )
    def dashboard_page(self) -> PluginPage:
        return PluginPage.from_folder("./web")

    # ------------------------------------------------------------------
    # WebUI API
    # ------------------------------------------------------------------

    def _require_ready(self) -> None:
        if not self._ready or self.cfg is None or self.lorebook is None:
            raise HTTPException(503, "worldbook plugin is not ready")

    @register.api(method="GET", path="/status")
    async def api_status(self) -> dict[str, Any]:
        self._require_ready()
        assert self.cfg is not None and self.lorebook is not None
        assert self.sessions is not None

        active = [e for e in self.lorebook.entries if e.active]
        return {
            "plugin_id": PLUGIN_ID,
            "version": VERSION,
            "entry_count": len(self.lorebook),
            "active_entry_count": len(active),
            "session_count": len(self.sessions.snapshot()),
            "croniter_available": CRONITER_AVAILABLE,
            "config": {
                "max_inject_count": self.cfg.max_inject_count,
                "allow_same_priority": self.cfg.allow_same_priority,
                "allow_llm_write": self.cfg.allow_llm_write,
            },
            "templates": sorted(Template.values()),
            "template_defaults": _template_defaults(),
            "holiday_filters": list(HOLIDAY_FILTERS),
            "system_zone": {
                "templates": ["group", "resident"],
                "permanent": True,
            },
            "data_dir": str(self.cfg.data_dir),
        }

    @register.api(method="GET", path="/entries")
    async def api_entries(self) -> dict[str, Any]:
        self._require_ready()
        assert self.lorebook is not None
        return {"entries": self.lorebook.snapshot(), "count": len(self.lorebook)}

    @register.api(method="POST", path="/entries")
    async def api_create_entry(self, payload: dict) -> dict[str, Any]:
        self._require_ready()
        assert self.lorebook is not None

        fields = self._clean_payload(payload)
        name = fields.pop("name", "")
        content = fields.pop("content", "")
        if not name:
            raise HTTPException(400, "name is required")
        if not content:
            raise HTTPException(400, "content is required")
        if fields.get("template") in ("group", "user") and not fields.get("scope"):
            raise HTTPException(400, "scope is required for group/user entries")
        if self.lorebook.get(name) is not None:
            raise HTTPException(409, f"entry already exists: {name}")

        entry_data = dict(fields)
        entry_data["name"] = name
        entry_data["content"] = content

        try:
            created = self.lorebook.add_entries([entry_data])
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

        if not created:
            raise HTTPException(500, "entry was not created")

        entry = self.lorebook.get(created[0])
        return {"ok": True, "entry": entry.snapshot() if entry else None}

    @register.api(method="PUT", path="/entries/{name:path}")
    async def api_update_entry(self, name: str, payload: dict) -> dict[str, Any]:
        self._require_ready()
        assert self.lorebook is not None

        previous = self.lorebook.get(name)
        if previous is None:
            raise HTTPException(404, f"entry not found: {name}")
        was_fixed = previous.is_fixed_entry
        before = previous.semantic_data()

        fields = self._clean_payload(payload)
        if "content" in fields and not fields["content"].strip():
            raise HTTPException(400, "content cannot be empty")
        effective_template = fields.get("template") or previous.template.value
        effective_scope = fields.get("scope", previous.scope)
        if effective_template in ("group", "user") and not effective_scope:
            raise HTTPException(400, "scope is required for group/user entries")

        try:
            entry = self.lorebook.update_entry(name, fields)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e)) from e

        assert self.sessions is not None
        # Retained fixed priorities have no effect and must not reset activation.
        priority_only = (
            was_fixed
            and entry.is_fixed_entry
            and entry.enabled
            and before == entry.semantic_data()
        )
        if not priority_only:
            self.sessions.purge([name, entry.name])

        return {"ok": True, "entry": entry.snapshot()}

    @register.api(method="DELETE", path="/entries/{name:path}")
    async def api_delete_entry(self, name: str) -> dict[str, Any]:
        self._require_ready()
        assert self.lorebook is not None

        removed, _missing = self.lorebook.remove_entries([name])
        if not removed:
            raise HTTPException(404, f"entry not found: {name}")

        assert self.sessions is not None
        self.sessions.purge(removed)

        return {"ok": True, "removed": removed}

    @register.api(method="POST", path="/entries/import")
    async def api_import_entries(self, payload: dict) -> dict[str, Any]:
        self._require_ready()
        assert self.lorebook is not None

        filename = str(payload.get("filename") or "entries.json")
        content = payload.get("content")
        replace = bool(payload.get("replace"))
        if not isinstance(content, str) or not content.strip():
            raise HTTPException(400, "file content is required")

        try:
            kind = detect_kind(filename)
            items = load_payload(kind, content)
        except LoreFileError as e:
            raise HTTPException(400, str(e)) from e

        for item in items:
            item_template = str(
                item.get("template") or item.get("__template_key") or "default"
            ).strip().lower()
            if item_template in ("group", "user"):
                scope = item.get("scope") or []
                if isinstance(scope, str):
                    scope = [scope]
                if not [s for s in scope if str(s).strip()]:
                    raise HTTPException(
                        400,
                        f"scope is required for group/user entries: "
                        f"{item.get('name') or '' }",
                    )

        if replace:
            try:
                added, removed = self.lorebook.replace_all(items)
            except ValueError as e:
                raise HTTPException(400, str(e)) from e

            assert self.sessions is not None
            self.sessions.clear_all()
            return {
                "ok": True,
                "added": added,
                "added_count": len(added),
                "skipped_count": 0,
                "removed_count": len(removed),
                "replaced": True,
            }

        try:
            added = self.lorebook.add_entries(items, skip_existing=True)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

        return {
            "ok": True,
            "added": added,
            "added_count": len(added),
            "skipped_count": max(0, len(items) - len(added)),
            "removed_count": 0,
            "replaced": False,
        }

    @register.api(method="POST", path="/entries/export")
    async def api_export_entries(self, payload: dict) -> dict[str, Any]:
        self._require_ready()
        assert self.lorebook is not None

        fmt = str(payload.get("format") or "json").lower()
        if fmt not in ("json", "yaml"):
            raise HTTPException(400, f"unsupported format: {fmt}")

        raw_names = payload.get("names")
        names = None
        if isinstance(raw_names, list) and raw_names:
            names = [str(n) for n in raw_names]

        entries = self.lorebook.export_entries(names)
        if not entries:
            raise HTTPException(400, "no entries to export")

        content = dump_payload(fmt, entries)
        return {
            "ok": True,
            "filename": f"worldbook_entries.{fmt}",
            "content": content,
            "mime": "application/json" if fmt == "json" else "application/yaml",
        }

    # ------------------------------------------------------------------
    # Settings (written straight to the host config file, no re-init)
    # ------------------------------------------------------------------

    @register.api(method="GET", path="/settings")
    async def api_get_settings(self) -> dict[str, Any]:
        self._require_ready()
        return {"config": self._settings_snapshot()}

    @register.api(method="POST", path="/settings")
    async def api_save_settings(self, payload: dict) -> dict[str, Any]:
        self._require_ready()
        assert self.cfg is not None

        values = self._coerce_settings(payload)
        self._persist_settings(values)

        self.cfg.max_inject_count = values["max_inject_count"]
        self.cfg.allow_same_priority = values["allow_same_priority"]
        self.cfg.allow_llm_write = values["allow_llm_write"]

        return {"ok": True, "config": values}

    def _settings_snapshot(self) -> dict[str, Any]:
        assert self.cfg is not None
        return {
            "max_inject_count": self.cfg.max_inject_count,
            "allow_same_priority": self.cfg.allow_same_priority,
            "allow_llm_write": self.cfg.allow_llm_write,
        }

    def _coerce_settings(self, payload: dict) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise HTTPException(400, "payload must be an object")

        values = self._settings_snapshot()

        if "max_inject_count" in payload:
            raw = payload.get("max_inject_count")
            try:
                values["max_inject_count"] = max(0, int(raw))
            except (TypeError, ValueError) as e:
                raise HTTPException(400, f"invalid max_inject_count: {e}") from e

        for key in ("allow_same_priority", "allow_llm_write"):
            if key in payload:
                values[key] = bool(payload.get(key))

        return values

    def _persist_settings(self, values: dict[str, Any]) -> None:
        """Write the plugin config file without re-initialising the plugin.

        ``PluginManager.update_plugin_config`` terminates and recreates the
        instance, which would drop every active session. Updating the file and
        the in-memory config here has the same effect on the running instance
        without the restart.
        """
        path = self._plugin_config_path()
        if path is None:
            return

        path.parent.mkdir(parents=True, exist_ok=True)

        existing: dict[str, Any] = {}
        try:
            if path.exists():
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[worldbook] could not read {path}: {e}")

        merged = dict(existing)
        merged.update(values)

        fd, tmp = tempfile.mkstemp(
            prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                json.dump(merged, fp, ensure_ascii=False, indent=4)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

        manager = getattr(self.ctx, "plugin_mgr", None)
        configs = getattr(manager, "plugin_configs", None)
        if isinstance(configs, dict):
            configs[PLUGIN_ID] = merged

    def _plugin_config_path(self) -> Path | None:
        try:
            from core.plugin.manager import PLUGIN_CONFIG_DIR

            return Path(PLUGIN_CONFIG_DIR) / f"{PLUGIN_ID}.json"
        except Exception:  # noqa: BLE001 - older hosts may not expose it
            logger.debug("[worldbook] PLUGIN_CONFIG_DIR unavailable, using data dir")

        data_dir = getattr(self.cfg, "data_dir", None)
        if data_dir is None:
            return None
        # <data>/plugin_data/<plugin_id> -> <data>/config/plugins/<plugin_id>.json
        return Path(data_dir).parents[1] / "config" / "plugins" / f"{PLUGIN_ID}.json"

    @register.api(method="GET", path="/sessions")
    async def api_sessions(self) -> dict[str, Any]:
        self._require_ready()
        assert self.sessions is not None
        return {"sessions": self.sessions.snapshot()}

    @register.api(method="POST", path="/sessions/remove")
    async def api_session_remove(self, payload: dict) -> dict[str, Any]:
        self._require_ready()
        assert self.sessions is not None

        session_id = str(payload.get("session_id") or "").strip()
        raw_names = payload.get("names") or []
        if not session_id:
            raise HTTPException(400, "session_id is required")
        if not isinstance(raw_names, list) or not raw_names:
            raise HTTPException(400, "names is required")

        removed = self.sessions.remove(session_id, [str(n) for n in raw_names])
        return {"ok": True, "removed": removed}

    @register.api(method="POST", path="/sessions/clear")
    async def api_session_clear(self, payload: dict) -> dict[str, Any]:
        self._require_ready()
        assert self.sessions is not None

        session_id = str(payload.get("session_id") or "").strip()
        if not session_id:
            self.sessions.clear_all()
            return {"ok": True, "cleared": "all"}

        return {"ok": True, "cleared": self.sessions.clear(session_id)}

    # ------------------------------------------------------------------
    # Payload helpers
    # ------------------------------------------------------------------

    def _clean_payload(self, payload: dict) -> dict[str, Any]:
        """Validate WebUI input and keep only the keys that were provided."""
        if not isinstance(payload, dict):
            raise HTTPException(400, "payload must be an object")

        fields: dict[str, Any] = {}

        try:
            if "name" in payload:
                fields["name"] = str(payload.get("name") or "").strip()
            if "content" in payload:
                fields["content"] = str(payload.get("content") or "")
            if "template" in payload:
                template = str(payload.get("template") or "default").strip().lower()
                if template not in Template.values():
                    raise HTTPException(400, f"unknown template: {template}")
                fields["template"] = template
            if "enabled" in payload:
                fields["enabled"] = bool(payload.get("enabled"))
            if "priority" in payload:
                fields["priority"] = int(payload.get("priority") or 0)
            if "scope" in payload:
                scope = payload.get("scope") or []
                if isinstance(scope, str):
                    scope = [scope]
                fields["scope"] = [str(s).strip() for s in scope if str(s).strip()]
            if "keywords" in payload:
                keywords = payload.get("keywords") or []
                if isinstance(keywords, str):
                    keywords = split_keywords(keywords)
                fields["keywords"] = [str(k) for k in keywords if str(k)]
            if "probability" in payload:
                fields["probability"] = min(
                    1.0, max(0.0, float(payload.get("probability") or 0.0))
                )
            if "cron" in payload:
                cron = str(payload.get("cron") or "").strip()
                if cron and not is_valid_cron(cron):
                    raise HTTPException(400, f"invalid cron expression: {cron}")
                fields["cron"] = cron
            if "holiday_filter" in payload:
                value = str(payload.get("holiday_filter") or "ignore")
                if value not in HOLIDAY_FILTERS:
                    raise HTTPException(400, f"unknown holiday filter: {value}")
                fields["holiday_filter"] = value
            if "duration" in payload:
                fields["duration"] = max(0, int(payload.get("duration") or 0))
            if "times" in payload:
                fields["times"] = max(0, int(payload.get("times") or 0))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, f"invalid field value: {e}") from e

        return fields
