"""Entry persistence."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .log import logger


class EntryStore:
    """JSON file holding every entry definition.

    Writes go through a temporary file in the same directory followed by
    ``os.replace``, so a crash never leaves a half written catalogue behind.
    """

    def __init__(self, path: Path, *, default_lorefile: Path | None = None):
        self.path = Path(path)
        self.default_lorefile = Path(default_lorefile) if default_lorefile else None

        # True when the last load came from the bundled book instead of the
        # catalogue file: those entries still need template defaults applied.
        self.seeded = False

    def load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return self._seed_from_default()

        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"[store] cannot read {self.path}: {e}")
            return []

        if isinstance(data, dict) and "entries" in data:
            data = data["entries"]
        if not isinstance(data, list):
            logger.error(f"[store] {self.path} does not contain a list of entries")
            return []

        return [item for item in data if isinstance(item, dict)]

    def _seed_from_default(self) -> list[dict[str, Any]]:
        lorefile = self.default_lorefile
        if lorefile is None or not lorefile.exists():
            return []

        from .lorefile import load as load_lorefile

        try:
            items = load_lorefile(lorefile)
        except Exception as e:  # noqa: BLE001 - a broken seed must not stop startup
            logger.error(f"[store] cannot load default lorebook {lorefile}: {e}")
            return []

        logger.info(
            f"[store] seeding entries from {lorefile.name} ({len(items)} entries)"
        )
        self.seeded = True
        self.save(items)
        return items

    def save(self, items: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"entries": items}

        fd, tmp_name = tempfile.mkstemp(
            prefix=self.path.name + ".", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                json.dump(payload, fp, ensure_ascii=False, indent=2)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
