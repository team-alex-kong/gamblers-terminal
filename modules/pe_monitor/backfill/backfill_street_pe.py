"""Additive backfill of historical Street P/E (`street_eps`, `street_eps_q`,
`street_pe`) for same-currency tickers using split-adjusted daily closes.

Usage (from repo root or modules/pe_monitor/):
    uv run --no-sync python modules/pe_monitor/backfill/backfill_street_pe.py --days 365
    uv run --no-sync python modules/pe_monitor/backfill/backfill_street_pe.py --days 720 GOOG NVDA
    uv run --no-sync python modules/pe_monitor/backfill/backfill_street_pe.py --days 365 --dry-run
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd
import yfinance as yf

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from modules.pe_monitor import config, fetcher, storage  # noqa: E402

MAX_DAYS = 5 * 365
MAX_QUARTER_GAP_DAYS = 150
PRICE_TOLERANCE_DAYS = 14


def parse_days(value: str) -> int:
    days = int(value)
    if not 1 <= days <= MAX_DAYS:
        raise argparse.ArgumentTypeError(f"--days must be between 1 and {MAX_DAYS} (5 years)")
    return days


def _reported_quarters(yt: yf.Ticker) -> list[tuple[date, float]]:
    ed = yt.get_earnings_dates(limit=40)
    if ed is None or ed.empty:
        return []
    eps = ed.dropna(subset=["Reported EPS"]).sort_index()["Reported EPS"]
    by_date = {(ts.date() if hasattr(ts, "date") else ts): float(v) for ts, v in eps.items()}
    return sorted(by_date.items())


def _as_of_date(row: dict[str, Any], tz: ZoneInfo | None, first_live_date: str | None = None) -> date:
    """Exchange trading date observed by `row`, aligning +08:00 live snapshots."""
    raw = row.get("last_crawl_at")
    if not raw and first_live_date and row["date"] >= first_live_date:
        raw = f'{row["date"]}T14:41:00+08:00'
    if tz is not None and isinstance(raw, str):
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is not None:
                local = dt.astimezone(tz)
                return local.date() - timedelta(days=1) if local.hour < 16 else local.date()
        except ValueError:
            pass
    return date.fromisoformat(row["date"])


def build_street_rows(
    existing_rows: list[dict[str, Any]],
    quarters: list[tuple[date, float]],
    bars: pd.DataFrame,
    tz: ZoneInfo | None = None,
    first_live_date: str | None = None,
) -> list[dict[str, Any]]:
    """Build additive `street_*` updates for existing rows lacking `street_eps`."""
    todo = [r for r in existing_rows if r.get("street_eps") is None]
    if not todo or len(quarters) < 4 or bars.empty:
        return []
    as_of = [_as_of_date(r, tz, first_live_date) for r in todo]
    idx = pd.DatetimeIndex(as_of)
    closes = bars["Close"].reindex(idx, method="ffill", tolerance=pd.Timedelta(days=PRICE_TOLERANCE_DAYS))
    out: list[dict[str, Any]] = []
    for r, d, close in zip(todo, as_of, closes, strict=True):
        if pd.isna(close) or float(close) <= 0:
            continue
        applicable = [q for q in quarters if q[0] <= d]
        if len(applicable) < 4:
            continue
        win = applicable[-4:]
        if any((win[k + 1][0] - win[k][0]).days > MAX_QUARTER_GAP_DAYS for k in range(3)):
            continue
        qs = [eps for _, eps in win]
        street_eps = sum(qs)
        street_pe = float(close) / street_eps if street_eps > 0 else None
        out.append({
            "date": r["date"],
            "street_eps": street_eps,
            "street_eps_q": json.dumps(qs),
            "street_pe": street_pe,
        })
    return out


def backfill_ticker(
    ticker: str,
    db_path: str,
    days: int,
    *,
    dry_run: bool = False,
    today: date | None = None,
    first_live_date: str | None = None,
) -> tuple[int, str]:
    """Fill NULL `street_*` columns for `ticker` over the last `days` calendar days."""
    ref = today or date.today()
    start_date = (ref - timedelta(days=days)).isoformat()
    existing = storage.read_history(db_path, ticker, start_date=start_date)
    if not existing:
        return 0, "no stored history in window"
    yt = yf.Ticker(ticker)
    info = yt.info
    trade_ccy = info.get("currency")
    eps_ccy = fetcher.earnings_currency(yt, info.get("financialCurrency"))
    if not trade_ccy or trade_ccy != eps_ccy:
        return 0, f"ineligible ({trade_ccy}/{eps_ccy})"
    quarters = _reported_quarters(yt)
    if len(quarters) < 4:
        return 0, "fewer than 4 reported quarters"
    tz_name = info.get("exchangeTimezoneName") or info.get("timeZoneFullName")
    try:
        tz = ZoneInfo(tz_name) if isinstance(tz_name, str) else None
    except ZoneInfoNotFoundError:
        tz = None
    bar_start = (date.fromisoformat(existing[0]["date"]) - timedelta(days=PRICE_TOLERANCE_DAYS)).isoformat()
    bars = fetcher.fetch_daily_bars(ticker, bar_start)
    updates = build_street_rows(existing, quarters, bars, tz=tz, first_live_date=first_live_date)
    if not updates:
        return 0, "nothing to fill"
    if dry_run:
        return len(updates), "dry-run"
    _, filled = storage.merge_history(db_path, ticker, updates)
    return filled, "ok"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Additive backfill of historical Street P/E for same-currency tickers."
    )
    parser.add_argument("tickers", nargs="*", help="Tickers to backfill (default: all in config.toml)")
    parser.add_argument(
        "--days", type=parse_days, default=365,
        help=f"Lookback window in days, 1..{MAX_DAYS} (default: 365)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Report fillable rows without writing")
    args = parser.parse_args(argv)

    cfg = config.load_config()
    storage.init_db(cfg["database_path"])
    tickers = [t.upper() for t in args.tickers] or cfg["tickers"]

    print(f"Backfilling Street P/E for {len(tickers)} ticker(s), last {args.days} days"
          f"{' (dry-run)' if args.dry_run else ''}...\n")
    ok = skipped = 0
    for t in tickers:
        try:
            filled, status = backfill_ticker(
                t, cfg["database_path"], args.days,
                dry_run=args.dry_run, first_live_date=cfg.get("first_live_collection_date"),
            )
            if filled:
                print(f"  {t}: +{filled} filled ({status})")
                ok += 1
            else:
                print(f"  {t}: skipped — {status}")
                skipped += 1
        except Exception as e:
            print(f"  {t}: failed — {e}")
            skipped += 1
    print(f"\nDone. {ok} updated, {skipped} skipped/failed.")


if __name__ == "__main__":
    main()
