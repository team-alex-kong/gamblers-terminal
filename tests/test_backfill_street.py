import argparse
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from modules.pe_monitor import fetcher, storage
from modules.pe_monitor.backfill import backfill_street_pe as bs


def test_parse_days_bounds() -> None:
    assert bs.parse_days("365") == 365
    assert bs.parse_days("1825") == 1825
    for bad in ("0", "-10", "1826"):
        with pytest.raises(argparse.ArgumentTypeError):
            bs.parse_days(bad)


def test_build_street_rows_gap_loss_and_existing() -> None:
    quarters = [
        (date(2025, 1, 15), 1.0),
        (date(2025, 4, 15), 2.0),
        (date(2025, 7, 15), 3.0),
        (date(2025, 10, 15), 4.0),   # clean 4Q window -> sum 10.0
        (date(2026, 4, 20), -12.0),  # 187d gap -> rejected
        (date(2026, 7, 20), 1.0),
        (date(2026, 10, 20), 1.0),
        (date(2027, 1, 20), 1.0),    # clean 4Q loss window -> sum -9.0
    ]
    bars = pd.DataFrame(
        {"Close": [100.0, 90.0, 80.0], "Volume": [1, 1, 1]},
        index=pd.DatetimeIndex(["2025-10-20", "2026-04-21", "2027-01-21"]),
    )
    rows: list[dict[str, Any]] = [
        {"date": "2025-10-20", "street_eps": None},
        {"date": "2025-10-21", "street_eps": 99.0},   # already populated -> skipped
        {"date": "2026-04-21", "street_eps": None},   # gap window -> skipped
        {"date": "2027-01-21", "street_eps": None},   # loss window -> street_pe None
    ]
    out = bs.build_street_rows(rows, quarters, bars)
    assert out == [
        {"date": "2025-10-20", "street_eps": 10.0, "street_eps_q": "[1.0, 2.0, 3.0, 4.0]", "street_pe": 10.0},
        {"date": "2027-01-21", "street_eps": -9.0, "street_eps_q": "[-12.0, 1.0, 1.0, 1.0]", "street_pe": None},
    ]


def test_build_street_rows_aligns_live_crawl_timezone() -> None:
    quarters = [
        (date(2025, 1, 15), 1.0),
        (date(2025, 4, 15), 2.0),
        (date(2025, 7, 15), 3.0),
        (date(2025, 10, 15), 4.0),   # sum = 10.0
        (date(2026, 1, 6), 6.0),     # new quarter on Tue Jan 6 -> sum = 15.0
    ]
    bars = pd.DataFrame(
        {"Close": [100.0, 150.0], "Volume": [1, 1]},
        index=pd.DatetimeIndex(["2026-01-05", "2026-01-06"]),
    )
    ny = ZoneInfo("America/New_York")
    rows: list[dict[str, Any]] = [
        # Pre-live Wayback row (date < first_live_date, has forward_pe) -> stays on Jan 5
        {"date": "2026-01-05", "street_eps": None, "forward_pe": 11.0},
        # Live-era row without last_crawl_at -> defaults to 14:41+08:00 (01:41 EST) -> Mon Jan 5
        {"date": "2026-01-06", "street_eps": None, "forward_pe": 12.0},
        # Intraday crawl: Tue 22:30+08:00 == Tue 09:30 EST (< 16:00 close) -> Mon Jan 5 (no lookahead)
        {"date": "2026-01-06", "street_eps": None, "last_crawl_at": "2026-01-06T22:30:00+08:00"},
        # Post-close crawl: Wed 05:30+08:00 == Tue 16:30 EST (>= 16:00 close) -> Tue Jan 6
        {"date": "2026-01-07", "street_eps": None, "last_crawl_at": "2026-01-07T05:30:00+08:00"},
    ]
    out = [(r["date"], r["street_eps"], r["street_pe"])
           for r in bs.build_street_rows(rows, quarters, bars, tz=ny, first_live_date="2026-01-06")]
    assert out == [
        ("2026-01-05", 10.0, 10.0),
        ("2026-01-06", 10.0, 10.0),
        ("2026-01-06", 10.0, 10.0),
        ("2026-01-07", 15.0, 10.0),
    ]


def test_backfill_ticker_additive_and_currency_gated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    db = str(tmp_path / "pe.db")
    storage.init_db(db)
    storage.append_snapshot(db, "AAA", {"date": "2026-01-05", "price": 50.0, "ttm_pe": 12.0})
    storage.append_snapshot(db, "AAA", {"date": "2026-01-06", "price": 52.0, "ttm_pe": 13.0, "street_eps": 13.0, "street_pe": 4.0})
    storage.append_snapshot(db, "TSM", {"date": "2026-01-05", "price": 200.0})
    storage.append_snapshot(db, "ADR", {"date": "2026-01-05", "price": 80.0})

    ed = pd.DataFrame(
        {"Reported EPS": [1.0, 2.0, 3.0, 4.0]},
        index=pd.DatetimeIndex(["2025-01-15", "2025-04-15", "2025-07-15", "2025-10-15"]),
    )
    bars = pd.DataFrame({"Close": [200.0], "Volume": [10]}, index=pd.DatetimeIndex(["2026-01-05"]))
    infos = {
        "AAA": ({"currency": "USD", "financialCurrency": "USD"}, pd.DataFrame()),
        "TSM": ({"currency": "USD", "financialCurrency": "TWD"}, pd.DataFrame({"currency": ["USD"]})),
        "ADR": ({"currency": "USD", "financialCurrency": "CNY"}, pd.DataFrame({"currency": ["CNY"]})),
    }
    monkeypatch.setattr(
        "modules.pe_monitor.backfill.backfill_street_pe.yf.Ticker",
        lambda t: SimpleNamespace(info=infos[t][0], earnings_estimate=infos[t][1], get_earnings_dates=lambda limit: ed),
    )
    monkeypatch.setattr(fetcher, "fetch_daily_bars", lambda _t, _s: bars)

    assert bs.backfill_ticker("ADR", db, 30, today=date(2026, 1, 10)) == (0, "ineligible (USD/CNY)")
    assert bs.backfill_ticker("TSM", db, 30, dry_run=True, today=date(2026, 1, 10)) == (1, "dry-run")
    assert bs.backfill_ticker("AAA", db, 30, dry_run=True, today=date(2026, 1, 10)) == (1, "dry-run")
    assert bs.backfill_ticker("AAA", db, 30, today=date(2026, 1, 10)) == (1, "ok")

    hist = {r["date"]: r for r in storage.read_history(db, "AAA")}
    assert (hist["2026-01-05"]["price"], hist["2026-01-05"]["ttm_pe"], hist["2026-01-05"]["street_pe"]) == (50.0, 12.0, 20.0)
    assert hist["2026-01-05"]["street_eps_q"] == "[1.0, 2.0, 3.0, 4.0]"
    assert (hist["2026-01-06"]["street_eps"], hist["2026-01-06"]["street_pe"]) == (13.0, 4.0)
