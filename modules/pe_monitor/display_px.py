"""Display-only daily bars for the price/volume panels: Yahoo's split-adjusted
series, re-fetched each scheduled tick and kept in memory, never stored."""

import logging
from datetime import date, timedelta
from typing import Any

import pandas as pd

from . import fetcher, storage

logger = logging.getLogger(__name__)
_bars: dict[str, pd.DataFrame] = {}


def refresh(tickers: list[str], db_path: str) -> None:
    """On failure a ticker keeps its last good frame."""
    for t in tickers:
        try:
            if first := storage.earliest_value_date(db_path, t, "date"):
                start = date.fromisoformat(first) - timedelta(days=14)
                _bars[t] = fetcher.fetch_daily_bars(t, start.isoformat())
        except Exception as e:
            logger.warning("Could not fetch daily bars for %s: %s", t, e)


def merge(ticker: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows before the last cached bar take its close (as of, ≤14 days back) and
    same-day volume; later rows, or all rows when nothing is cached, keep stored values."""
    bars = _bars.get(ticker)
    if bars is None:
        return rows
    last = bars.index[-1].date().isoformat()
    idx = pd.DatetimeIndex([r["date"] for r in rows])
    close = bars["Close"].reindex(idx, method="ffill", tolerance=pd.Timedelta(days=14))
    vol = bars["Volume"].reindex(idx)
    return [r if r["date"] >= last else
            {**r, "price": None if pd.isna(c) else float(c), "volume": None if pd.isna(v) else int(v)}
            for r, c, v in zip(rows, close, vol, strict=True)]
