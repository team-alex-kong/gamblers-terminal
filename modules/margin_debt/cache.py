"""In-memory cache and scheduler for the Margin Debt module."""

from contextlib import AbstractContextManager

from core.module import Busy as Busy, StateCache, periodic_job

from . import config, core

_cache = StateCache(
    "margin_debt",
    lambda: core.compute(),
    {"computed_at": None, "as_of": None, "rows": [], "latest": None, "stale": False, "last_error": None},
)
get, refresh = _cache.get, _cache.refresh


def scheduler_lifespan() -> AbstractContextManager[None]:
    return periodic_job("margin_debt", refresh, config.REFRESH_INTERVAL_SECONDS, Busy)
