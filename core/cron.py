"""Cron helpers.

KiraAI ships no scheduler, so scheduled entries do not own timers: the cron
expression is evaluated on demand and turned into "when did this last fire".
That instant opens the activation window, exactly like the APScheduler job did
in the original plugin.
"""

from __future__ import annotations

from datetime import datetime

try:
    from croniter import croniter

    CRONITER_AVAILABLE = True
except ImportError:  # pragma: no cover - dependency missing in a broken install
    croniter = None  # type: ignore[assignment]
    CRONITER_AVAILABLE = False

from .log import logger


def is_valid_cron(expr: str) -> bool:
    """A schedule expression must have the standard five fields."""
    expr = (expr or "").strip()
    if len(expr.split()) != 5:
        return False
    if not CRONITER_AVAILABLE:
        return True
    try:
        return bool(croniter.is_valid(expr))
    except Exception:  # noqa: BLE001 - third-party cron parser raises many types
        return False


def previous_fire_time(expr: str, now: datetime | None = None) -> float | None:
    """Timestamp of the most recent scheduled instant, or None when unusable."""
    if not CRONITER_AVAILABLE:
        logger.warning("[cron] croniter is missing, scheduled entries stay dormant")
        return None

    base = now or datetime.now()
    try:
        return croniter(expr, base).get_prev(datetime).timestamp()
    except (ValueError, KeyError) as e:
        logger.warning(f"[cron] invalid expression {expr!r}: {e}")
        return None
