"""Chinese holiday calendar used by date filtered entries."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date
from pathlib import Path

from .log import logger

CDN_BASE = "https://fastly.jsdelivr.net/gh/NateScarlet/holiday-cn@master"
FETCH_TIMEOUT = 8


def _default_fetch(year: int) -> dict:
    url = f"{CDN_BASE}/{year}.json"
    request = urllib.request.Request(url, headers={"User-Agent": "KiraAI-worldbook"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


class HolidayCalendar:
    """Year based holiday cache.

    One file per year under the plugin data dir. A year is downloaded only when
    its file is missing, never refreshed on a timer. Fetching runs in a daemon
    thread so a slow CDN never delays a model request; until the data lands the
    calendar falls back to "weekdays are workdays".
    """

    def __init__(
        self,
        cache_dir: Path,
        *,
        fetch: Callable[[int], dict] | None = None,
        today: Callable[[], date] | None = None,
    ):
        self.cache_dir = Path(cache_dir)
        self._cache: dict[int, tuple[frozenset[str], frozenset[str]]] = {}
        self._inflight: set[int] = set()
        self._lock = threading.Lock()
        self._fetch = fetch or _default_fetch
        self._today = today or date.today

    # ---------------------------------------------------------------
    # Cache handling
    # ---------------------------------------------------------------

    def _path(self, year: int) -> Path:
        return self.cache_dir / f"{year}.json"

    def _load_file(self, year: int) -> tuple[frozenset[str], frozenset[str]] | None:
        path = self._path(year)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[holidays] unreadable cache {path.name}: {e}")
            return None
        return self._parse(data)

    @staticmethod
    def _parse(data: dict) -> tuple[frozenset[str], frozenset[str]]:
        off: set[str] = set()
        makeup: set[str] = set()
        for item in data.get("days", []) or []:
            day = str(item.get("date", ""))
            if not day:
                continue
            if item.get("isOffDay"):
                off.add(day)
            else:
                makeup.add(day)
        return frozenset(off), frozenset(makeup)

    def _cleanup_old_years(self, current: int) -> None:
        """Keep only the current year: a stale year is dead weight."""
        if not self.cache_dir.exists():
            return
        for path in self.cache_dir.glob("*.json"):
            if path.stem.isdigit() and int(path.stem) != current:
                try:
                    path.unlink()
                    logger.info(f"[holidays] removed stale cache {path.name}")
                except OSError as e:
                    logger.warning(f"[holidays] cannot remove {path.name}: {e}")

    def _ensure_year(self, year: int) -> None:
        if year in self._cache:
            return

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._cleanup_old_years(year)

        loaded = self._load_file(year)
        if loaded is not None:
            self._cache[year] = loaded
            return

        with self._lock:
            if year in self._inflight:
                return
            self._inflight.add(year)

        thread = threading.Thread(
            target=self._fetch_worker,
            args=(year,),
            name=f"holidays-{year}",
            daemon=True,
        )
        thread.start()
        logger.info(f"[holidays] {year} not cached yet, downloading in background")

    def _fetch_worker(self, year: int) -> None:
        try:
            data = self._fetch(year)
            parsed = self._parse(data)
            path = self._path(year)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            self._cache[year] = parsed
            logger.info(f"[holidays] cached {year} ({len(parsed[0])} days off)")
        except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as e:
            logger.warning(f"[holidays] download failed for {year}: {e}")
        finally:
            with self._lock:
                self._inflight.discard(year)

    # ---------------------------------------------------------------
    # Queries
    # ---------------------------------------------------------------

    def is_workday(self, day: date | None = None) -> bool:
        target = day or self._today()
        year = target.year
        self._ensure_year(year)

        data = self._cache.get(year)
        if data is None:
            return target.weekday() < 5

        key = target.isoformat()
        off, makeup = data
        if key in off:
            return False
        if key in makeup:
            return True
        return target.weekday() < 5

    def match_filter(self, name: str, day: date | None = None) -> bool:
        if name == "workday":
            return self.is_workday(day)
        if name == "holiday":
            return not self.is_workday(day)
        return True


_default_calendar: HolidayCalendar | None = None


def get_calendar() -> HolidayCalendar:
    if _default_calendar is None:
        raise RuntimeError("holiday calendar is not configured")
    return _default_calendar


def set_calendar(calendar: HolidayCalendar) -> None:
    global _default_calendar
    _default_calendar = calendar
