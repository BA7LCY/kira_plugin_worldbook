"""Entry catalog: add, update, remove and persist entries."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .config import PluginConfig
from .entry import LoreEntry
from .log import logger
from .store import EntryStore
from .template import Template

HOLIDAY_FILTERS = ("ignore", "workday", "holiday")


class Lorebook:
    """In-memory catalog backed by :class:`EntryStore`."""

    def __init__(
        self,
        cfg: PluginConfig,
        store: EntryStore,
        *,
        clock=None,
    ):
        self.cfg = cfg
        self.store = store
        self._clock = clock
        self.entry_map: dict[str, LoreEntry] = {}

    @property
    def entries(self) -> list[LoreEntry]:
        return list(self.entry_map.values())

    def get(self, name: str) -> LoreEntry | None:
        return self.entry_map.get(name)

    def initialize(self) -> None:
        items = self.store.load()
        # Idempotent for complete records; fills template defaults for the
        # bundled book and for hand-edited catalogue files.
        items = self._normalise_items(items)
        self._register_entry(items)
        logger.info(f"[lorebook] loaded {len(self.entry_map)} entries")

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _save_config(self) -> None:
        items = [e.to_dict() for e in sorted(self.entries, key=lambda e: e.sort_key())]
        self.store.save(items)

    def _new_entry(self, item: dict[str, Any]) -> LoreEntry:
        return LoreEntry(dict(item), clock=self._clock)

    def _register_entry(
        self, items: Iterable[dict[str, Any]], skip_same: bool = True
    ) -> list[LoreEntry]:
        created: list[LoreEntry] = []
        for item in items:
            name = str(item.get("name") or "").strip()
            content = item.get("content")
            if not name or not content:
                logger.warning(
                    f"[lorebook] skipped entry without name/content: {item!r}"
                )
                continue

            if name in self.entry_map and skip_same:
                logger.warning(f"[lorebook] duplicate entry name skipped: {name}")
                continue

            try:
                entry = self._new_entry(item)
            except (TypeError, ValueError) as e:
                logger.error(f"[lorebook] invalid entry {name}: {e}")
                continue

            self.entry_map[name] = entry
            created.append(entry)

        if created:
            self._save_config()
        return created

    # ------------------------------------------------------------------
    # Template defaults
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve(
        item: dict[str, Any], defaults: dict[str, Any], key: str, fallback: Any
    ) -> Any:
        if key in item:
            return item[key]
        if key in defaults:
            return defaults[key]
        return fallback

    def _resolve_priority(
        self,
        item: dict[str, Any],
        defaults: dict[str, Any],
        used: set[int] | None = None,
    ) -> int:
        """Explicit priority wins; otherwise take the first free slot above the template base."""
        taken = (
            set(used)
            if used is not None
            else {e.priority for e in self.entries if not e.is_fixed_entry}
        )
        try:
            if item.get("priority") is not None:
                priority = int(item["priority"])
                if used is not None:
                    used.add(priority)
                return priority
        except (TypeError, ValueError):
            pass

        base = int(defaults.get("priority", 50))
        priority = base + 1
        while priority in taken:
            priority += 1
        if used is not None:
            used.add(priority)
        return priority

    def _normalise_items(self, items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Apply template defaults to bundled-book entries before registration.

        The example book only carries name/content/keywords, while registration
        expects a complete record (priority in particular, which the catalogue
        sorts on). Entries that cannot be normalised are skipped with a warning
        instead of breaking plugin startup.
        """
        normalised: list[dict[str, Any]] = []
        used: set[int] = set()
        for item in items:
            name = str(item.get("name") or "").strip()
            content = item.get("content")
            if not name or not content:
                logger.warning(
                    f"[lorebook] skipped seed entry without name/content: {item!r}"
                )
                continue

            try:
                template = Template.from_data(item)
            except ValueError as e:
                logger.warning(
                    f"[lorebook] seed entry {name} has no usable template: {e}"
                )
                template = Template.DEFAULT

            defaults = template.defaults()
            entry_data: dict[str, Any] = dict(item)
            entry_data["template"] = template.value
            entry_data["name"] = name
            try:
                entry_data["enabled"] = bool(
                    self._resolve(item, defaults, "enabled", True)
                )
                entry_data["scope"] = list(self._resolve(item, defaults, "scope", []))
                entry_data["keywords"] = list(
                    self._resolve(item, defaults, "keywords", [])
                )
                entry_data["cron"] = str(self._resolve(item, defaults, "cron", ""))
                entry_data["duration"] = int(
                    self._resolve(item, defaults, "duration", 0)
                )
                entry_data["times"] = int(self._resolve(item, defaults, "times", 0))
                entry_data["probability"] = float(
                    self._resolve(item, defaults, "probability", 1.0)
                )
                kind = LoreEntry.classify_kind(
                    template,
                    entry_data["duration"],
                    entry_data["times"],
                    entry_data["probability"],
                )
                pool = set(used) if kind == "fixed" else used
                entry_data["priority"] = self._resolve_priority(item, defaults, pool)
            except (TypeError, ValueError) as e:
                logger.warning(f"[lorebook] skipped malformed seed entry {name}: {e}")
                continue

            entry_data.setdefault("holiday_filter", "ignore")
            normalised.append(entry_data)

        return normalised

    # ------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------

    def _build_candidate(self, item: dict[str, Any], used: set[int]) -> dict[str, Any]:
        """Validate one payload item and fill in its template defaults."""
        name = str(item.get("name") or "").strip()
        content = item.get("content")
        if not name or not content:
            raise ValueError(f"entry requires name and content: {item!r}")

        try:
            template = Template.from_data(item)
        except ValueError as e:
            raise ValueError(f"unknown template for entry {name}: {e}") from e

        defaults = template.defaults()
        entry_data: dict[str, Any] = dict(item)
        entry_data["template"] = template.value
        entry_data["name"] = name
        entry_data["enabled"] = bool(self._resolve(item, defaults, "enabled", True))
        entry_data["scope"] = list(self._resolve(item, defaults, "scope", []))
        entry_data["keywords"] = list(self._resolve(item, defaults, "keywords", []))
        entry_data["cron"] = str(self._resolve(item, defaults, "cron", ""))
        entry_data["duration"] = int(self._resolve(item, defaults, "duration", 0))
        entry_data["times"] = int(self._resolve(item, defaults, "times", 0))
        entry_data["probability"] = float(
            self._resolve(item, defaults, "probability", 1.0)
        )
        kind = LoreEntry.classify_kind(
            template,
            entry_data["duration"],
            entry_data["times"],
            entry_data["probability"],
        )
        pool = set(used) if kind == "fixed" else used
        entry_data["priority"] = self._resolve_priority(item, defaults, pool)

        # Kept when the source payload provides it (import round trip),
        # otherwise the template default applies.
        if "holiday_filter" not in entry_data:
            entry_data["holiday_filter"] = "ignore"

        return entry_data

    def add_entries(
        self, items: list[dict[str, Any]], *, skip_existing: bool = True
    ) -> list[str]:
        """Add entries using template defaults, like the original plugin."""
        candidates: list[dict[str, Any]] = []
        used = {e.priority for e in self.entries if not e.is_fixed_entry}
        for item in items:
            name = str(item.get("name") or "").strip()
            if name in self.entry_map:
                if skip_existing:
                    logger.warning(f"[lorebook] entry already exists: {name}")
                    continue
                raise ValueError(f"entry already exists: {name}")

            candidates.append(self._build_candidate(item, used))

        created = self._register_entry(candidates, skip_same=False)
        return [e.name for e in created]

    def replace_all(self, items: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
        """Validate the whole payload, then swap the catalogue in one go.

        Returns ``(created names, removed names)``. A malformed file raises
        before anything is cleared, so the current library survives a bad import.
        """
        candidates: list[dict[str, Any]] = []
        used: set[int] = set()
        seen: set[str] = set()
        for item in items:
            candidate = self._build_candidate(item, used)
            name = candidate["name"]
            if name in seen:
                raise ValueError(f"duplicate entry name in file: {name}")
            seen.add(name)
            candidates.append(candidate)

        # Construct every entry before touching the live catalogue: this also
        # rejects values the dataclass cannot coerce.
        entries = [self._new_entry(candidate) for candidate in candidates]

        removed = [e.name for e in self.entries]
        self.entry_map.clear()
        for entry in entries:
            self.entry_map[entry.name] = entry
        self._save_config()

        return [e.name for e in entries], removed

    def remove_entries(self, names: Iterable[str]) -> tuple[list[str], list[str]]:
        removed: list[str] = []
        missing: list[str] = []
        for name in names:
            if name in self.entry_map:
                del self.entry_map[name]
                removed.append(name)
            else:
                missing.append(name)

        if removed:
            self._save_config()
        return removed, missing

    def update_entry(self, name: str, fields: dict[str, Any]) -> LoreEntry:
        entry = self.entry_map.get(name)
        if entry is None:
            raise KeyError(name)

        new_name = str(fields.get("name") or name).strip()
        if new_name != name:
            if new_name in self.entry_map:
                raise ValueError(f"entry already exists: {new_name}")
            del self.entry_map[name]
            self.entry_map[new_name] = entry
            entry.name = new_name

        if "enabled" in fields:
            entry.enabled = bool(fields["enabled"])
        if "priority" in fields:
            entry.set_priority(int(fields["priority"]))
        if "scope" in fields:
            scope = fields["scope"]
            entry.scope = [str(s).strip() for s in scope if str(s).strip()]
        if "keywords" in fields:
            entry.set_keywords([str(k) for k in fields["keywords"]])
        if "probability" in fields:
            entry.probability = min(1.0, max(0.0, float(fields["probability"])))
        if "cron" in fields:
            entry.cron = str(fields["cron"] or "")
        if "holiday_filter" in fields:
            value = str(fields["holiday_filter"] or "ignore")
            entry.holiday_filter = value if value in HOLIDAY_FILTERS else "ignore"
        if "content" in fields:
            entry.content = str(fields["content"] or "")
        if "duration" in fields:
            entry.duration = max(0, int(fields["duration"]))
        if "times" in fields:
            entry.times = max(0, int(fields["times"]))
        if "template" in fields:
            entry._template = Template.from_data({"template": fields["template"]})

        self._save_config()
        return entry

    # ------------------------------------------------------------------
    # Views
    # ------------------------------------------------------------------

    def snapshot(self) -> list[dict[str, Any]]:
        out = []
        for entry in sorted(self.entries, key=lambda e: e.sort_key()):
            data = entry.snapshot()
            data["enabled_cron"] = entry.enabled_cron
            out.append(data)
        return out

    def export_entries(self, names: Iterable[str] | None = None) -> list[LoreEntry]:
        if names is None:
            return sorted(self.entries, key=lambda e: e.sort_key())
        wanted = set(names)
        return [
            e
            for e in sorted(self.entries, key=lambda e: e.sort_key())
            if e.name in wanted
        ]

    def __len__(self) -> int:
        return len(self.entry_map)

    def __repr__(self) -> str:
        return f"<Lorebook entries={len(self.entry_map)}>"
