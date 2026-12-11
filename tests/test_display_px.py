from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from yfinance import utils as yf_utils

from modules.pe_monitor import display_px, fetcher, scheduler, storage, views


def test_fetch_daily_bars_validates(monkeypatch: pytest.MonkeyPatch) -> None:
    idx = pd.DatetimeIndex(["2026-01-05 00:00", "2026-01-05 16:00", "2026-01-02", "2026-01-06"], tz="America/New_York")
    raw = pd.DataFrame({"Open": 1.0, "Close": [10.0, 11.0, 9.0, float("nan")], "Volume": [1, 2, 3, 4]}, index=idx)
    monkeypatch.setattr("modules.pe_monitor.fetcher.yf.Ticker", lambda _t: SimpleNamespace(history=lambda **_k: raw))
    df = fetcher.fetch_daily_bars("T", "2026-01-01")
    assert df.index.equals(pd.DatetimeIndex(["2026-01-02", "2026-01-05"]))
    assert (df["Close"].tolist(), list(df.columns)) == ([9.0, 11.0], ["Close", "Volume"])
    monkeypatch.setattr("modules.pe_monitor.fetcher.yf.Ticker", lambda _t: SimpleNamespace(history=lambda **_k: yf_utils.empty_df()))
    with pytest.raises(ValueError, match="no daily bars"):
        fetcher.fetch_daily_bars("T", "2026-01-01")


def test_refresh_keeps_last_good_frame(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    db = str(tmp_path / "pe.db")
    storage.init_db(db)
    storage.append_snapshot(db, "AAA", {"date": "2026-01-10", "price": 1.0})
    good = pd.DataFrame({"Close": [5.0], "Volume": [7]}, index=pd.DatetimeIndex(["2026-01-09"]))
    starts: list[str] = []

    def fake(_t: str, start: str) -> pd.DataFrame:
        starts.append(start)
        if len(starts) > 1:
            raise RuntimeError("down")
        return good

    monkeypatch.setattr(fetcher, "fetch_daily_bars", fake)
    monkeypatch.setattr(display_px, "_bars", {})
    display_px.refresh(["AAA", "NONE"], db)
    display_px.refresh(["AAA"], db)
    assert starts == ["2025-12-27", "2025-12-27"]
    assert display_px._bars == {"AAA": good}


def test_merge_swaps_bars_before_last_bar(monkeypatch: pytest.MonkeyPatch) -> None:
    bars = pd.DataFrame({"Close": [9.0, 10.0, 11.0, 12.0], "Volume": [90, 100, 110, 120]},
                        index=pd.DatetimeIndex(["2025-12-01", "2026-01-02", "2026-01-05", "2026-01-06"]))
    monkeypatch.setattr(display_px, "_bars", {"T": bars})
    fwd = {"forward_pe": 20.0, "forward_pe_interpolated": True, "forward_pe_ibes": 18.0, "forward_pe_ibes_interpolated": False}
    rows = [{"date": d, "price": 999.0, "volume": 5, **fwd}
            for d in ("2025-12-20", "2026-01-02", "2026-01-03", "2026-01-06", "2026-01-07")]
    out = display_px.merge("T", rows)
    assert [(r["price"], r["volume"]) for r in out] == [(None, None), (10.0, 100), (10.0, None), (999.0, 5), (999.0, 5)]
    assert all({k: r[k] for k in fwd} == fwd for r in out)
    assert type(out[1]["volume"]) is int and out[3] is rows[3] and rows[1]["price"] == 999.0
    assert display_px.merge("ZZZ", rows) is rows


def test_tick_refreshes_bars_after_busy_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def busy(*_a: object) -> None:
        calls.append("snap")
        raise scheduler.Busy()

    monkeypatch.setattr(scheduler, "snapshot_all", busy)
    monkeypatch.setattr(display_px, "refresh", lambda *_a: calls.append("bars"))
    monkeypatch.setattr(views, "_cfg", lambda: {"tickers": ["AAA"], "database_path": "x"})
    with pytest.raises(scheduler.Busy):
        views._tick()
    assert calls == ["snap", "bars"]
