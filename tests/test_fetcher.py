from types import SimpleNamespace

import pandas as pd
import pytest

from modules.pe_monitor import fetcher

EE_USD = pd.DataFrame({"avg": [-4.75, -3.64], "numberOfAnalysts": [24, 25]}, index=["0y", "+1y"])
EE_CNY = pd.DataFrame({"avg": [28.75], "numberOfAnalysts": [36]}, index=["+1y"])


@pytest.mark.parametrize("ccy, fin, ee, count, native", [
    ("USD", "USD", EE_USD, 25, None),
    ("HKD", "CNY", EE_CNY, 36, 28.75),
    ("CNY", "CNY", pd.DataFrame(), None, None),
], ids=["same-ccy", "cross-ccy", "no-estimate"])
def test_earnings_estimate_fields(monkeypatch: pytest.MonkeyPatch, ccy: str, fin: str, ee: pd.DataFrame, count: int | None, native: float | None) -> None:
    info = {"currentPrice": 10.0, "numberOfAnalystOpinions": 9, "currency": ccy, "financialCurrency": fin}
    monkeypatch.setattr("modules.pe_monitor.fetcher.yf.Ticker", lambda _t: SimpleNamespace(info=info, earnings_estimate=ee))
    snap = fetcher.YfinanceFetcher().fetch_pe("T")
    assert (snap["analyst_count"], snap["forward_eps_native"]) == (count, native)


@pytest.mark.parametrize("ccy, fin, eps, want", [
    ("USD", "USD", [4.0, 3.0, None, 2.0, 1.0, 9.0], (10.0, "[1.0, 2.0, 3.0, 4.0]", 2.0)),
    ("USD", "USD", [-5.0, 1.0, 1.0, 1.0], (-2.0, "[1.0, 1.0, 1.0, -5.0]", None)),
    ("USD", "USD", [1.0, 2.0, 3.0], (None, None, None)),
    ("HKD", "CNY", [1.0, 2.0, 3.0, 4.0], (None, None, None)),
    ("USD", "CNY", [1.0, 2.0, 3.0, 4.0], (None, None, None)),
], ids=["sum", "loss", "under-4q", "hkd-cny", "usd-cny"])
def test_street_fields(monkeypatch: pytest.MonkeyPatch, ccy: str, fin: str, eps: list[float | None], want: tuple[float | None, str | None, float | None]) -> None:
    calls: list[int] = []
    ed = pd.DataFrame({"Reported EPS": eps}, index=pd.date_range("2025-01-01", periods=len(eps), freq="QS")[::-1])

    def get_earnings_dates(limit: int) -> pd.DataFrame:
        calls.append(limit)
        return ed

    info = {"currentPrice": 20.0, "currency": ccy, "financialCurrency": fin}
    monkeypatch.setattr("modules.pe_monitor.fetcher.yf.Ticker", lambda _t: SimpleNamespace(
        info=info, earnings_estimate=pd.DataFrame(), get_earnings_dates=get_earnings_dates))
    snap = fetcher.YfinanceFetcher().fetch_pe("T")
    assert (snap["street_eps"], snap["street_eps_q"], snap["street_pe"]) == want
    assert bool(calls) == (ccy == fin == "USD")
