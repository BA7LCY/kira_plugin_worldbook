"""HolidayCalendar: one file per year, no refreshes, weekday fallback."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
from datetime import date

import pytest
from kira_plugin_worldbook.core.holidays import (
    HolidayCalendar,
    get_calendar,
    set_calendar,
)


def write_year(directory, year, days):
    directory.mkdir(parents=True, exist_ok=True)
    payload = {"days": [{"date": day, "isOffDay": off} for day, off in days.items()]}
    path = directory / (str(year) + ".json")
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def wait_idle(calendar, timeout=5.0):
    deadline = time.time() + timeout
    while calendar._inflight and time.time() < deadline:
        time.sleep(0.01)


def test_cached_year_is_used_without_any_fetch(tmp_path):
    write_year(tmp_path, 2026, {"2026-01-01": True, "2026-01-04": False})

    def explode(year):
        raise AssertionError("must not fetch a cached year")

    calendar = HolidayCalendar(tmp_path, fetch=explode)
    assert calendar.is_workday(date(2026, 1, 1)) is False
    assert calendar.is_workday(date(2026, 1, 4)) is True
    assert calendar.is_workday(date(2026, 1, 2)) is True


def test_holiday_and_workday_filters(tmp_path):
    write_year(tmp_path, 2026, {"2026-10-01": True})
    calendar = HolidayCalendar(
        tmp_path, fetch=lambda y: {"days": []}, today=lambda: date(2026, 10, 1)
    )

    assert calendar.match_filter("workday", date(2026, 10, 1)) is False
    assert calendar.match_filter("holiday", date(2026, 10, 1)) is True
    assert calendar.match_filter("ignore", date(2026, 10, 1)) is True
    assert calendar.match_filter("something-else", date(2026, 10, 1)) is True


def test_missing_year_is_downloaded_once(tmp_path):
    calls = []
    done = threading.Event()

    def fetch(year):
        calls.append(year)
        done.set()
        return {"days": [{"date": str(year) + "-01-01", "isOffDay": True}]}

    calendar = HolidayCalendar(tmp_path, fetch=fetch)
    calendar.is_workday(date(2026, 1, 1))
    assert done.wait(5.0) is True
    wait_idle(calendar)

    assert calls == [2026]
    assert (tmp_path / "2026.json").exists()
    assert calendar.is_workday(date(2026, 1, 1)) is False

    calendar.is_workday(date(2026, 2, 2))
    wait_idle(calendar)
    assert calls == [2026]


def test_stale_years_are_removed(tmp_path):
    write_year(tmp_path, 2025, {})
    write_year(tmp_path, 2026, {})

    calendar = HolidayCalendar(tmp_path, fetch=lambda y: {"days": []})
    calendar._ensure_year(2026)

    assert not (tmp_path / "2025.json").exists()
    assert (tmp_path / "2026.json").exists()


def test_download_failure_keeps_weekday_fallback(tmp_path):
    def fail(year):
        raise urllib.error.URLError("offline")

    calendar = HolidayCalendar(tmp_path, fetch=fail)
    assert calendar.is_workday(date(2026, 3, 7)) is False
    assert calendar.is_workday(date(2026, 3, 9)) is True
    wait_idle(calendar)
    assert not (tmp_path / "2026.json").exists()


def test_unreadable_cache_is_ignored(tmp_path):
    (tmp_path / "2026.json").write_text("{broken", encoding="utf-8")
    calendar = HolidayCalendar(tmp_path, fetch=lambda y: {"days": []})
    assert calendar.is_workday(date(2026, 3, 9)) is True


def test_get_calendar_requires_configuration():
    with pytest.raises(RuntimeError):
        get_calendar()


def test_set_calendar_installs_the_instance(tmp_path):
    calendar = HolidayCalendar(tmp_path, fetch=lambda y: {"days": []})
    set_calendar(calendar)
    assert get_calendar() is calendar
