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


def _patch_ticker(
    monkeypatch: pytest.MonkeyPatch, info: dict[str, object], eps: list[float | None], ee_ccy: str | None = None,
) -> list[int]:
    calls: list[int] = []
    ed = pd.DataFrame({"Reported EPS": eps}, index=pd.date_range("2025-01-01", periods=len(eps), freq="QS")[::-1])
    ee = pd.DataFrame({"currency": [ee_ccy]}, index=["+1y"]) if ee_ccy else pd.DataFrame()

    def get_earnings_dates(limit: int) -> pd.DataFrame:
        calls.append(limit)
        return ed

    monkeypatch.setattr("modules.pe_monitor.fetcher.yf.Ticker", lambda _t: SimpleNamespace(
        info=info, earnings_estimate=ee, get_earnings_dates=get_earnings_dates))
    return calls


@pytest.mark.parametrize("ccy, fin, ee_ccy, eps, want", [
    ("USD", "USD", None, [4.0, 3.0, None, 2.0, 1.0, 9.0], (10.0, "[1.0, 2.0, 3.0, 4.0]", 2.0)),
    ("CNY", "CNY", None, [4.0, 3.0, None, 2.0, 1.0, 9.0], (10.0, "[1.0, 2.0, 3.0, 4.0]", 2.0)),
    ("USD", "TWD", "USD", [4.0, 3.0, 2.0, 1.0], (10.0, "[1.0, 2.0, 3.0, 4.0]", 2.0)),
    ("USD", "USD", None, [-5.0, 1.0, 1.0, 1.0], (-2.0, "[1.0, 1.0, 1.0, -5.0]", None)),
    ("USD", "USD", None, [1.0, 2.0, 3.0], (None, None, None)),
    ("HKD", "CNY", "USD", [1.0, 2.0, 3.0, 4.0], (None, None, None)),
    ("USD", "CNY", "CNY", [1.0, 2.0, 3.0, 4.0], (None, None, None)),
    ("GBp", "GBP", None, [1.0, 2.0, 3.0, 4.0], (None, None, None)),
    (None, None, None, [1.0, 2.0, 3.0, 4.0], (None, None, None)),
], ids=["sum", "cny-cny", "adr-usd-ee", "loss", "under-4q", "hkd-usd-ee", "usd-cny", "gbp-subunit", "missing-ccy"])
def test_street_fields(
    monkeypatch: pytest.MonkeyPatch, ccy: str | None, fin: str | None, ee_ccy: str | None,
    eps: list[float | None], want: tuple[float | None, str | None, float | None],
) -> None:
    calls = _patch_ticker(monkeypatch, {"currentPrice": 20.0, "currency": ccy, "financialCurrency": fin}, eps, ee_ccy)
    snap = fetcher.YfinanceFetcher().fetch_pe("T")
    assert (snap["street_eps"], snap["street_eps_q"], snap["street_pe"]) == want
    assert bool(calls) == bool(ccy and ccy == (ee_ccy or fin))


def test_krx_reuses_street_eps(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch_ticker(monkeypatch, {"currentPrice": 100.0, "currency": "KRW", "financialCurrency": "KRW"}, [4.0, 3.0, 2.0, 1.0])
    snap = fetcher.get_fetcher("005930.KS").fetch_pe("005930.KS")
    assert (snap["trailing_eps"], snap["ttm_pe"], snap["street_eps"], snap["street_pe"]) == (10.0, 10.0, 10.0, 10.0)
    assert len(calls) == 1
