"""Fetch, parse, and derive FINRA margin debt, S&P 500, Nasdaq-100, and Baa–10Y metrics."""

import csv
import io
import math
import re
from typing import TypedDict

import openpyxl
import requests
import yfinance as yf

from . import config

_HTTP_TIMEOUT = 15
_MONTH_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
MIN_ROWS = 300
HEADER = (
    "Year-Month", "Debit Balances in Customers' Securities Margin Accounts",
    "Free Credit Balances in Customers' Cash Accounts", "Free Credit Balances in Customers' Securities Margin Accounts",
)
Month = TypedDict("Month", {
    "month": str, "debit": float, "net_credit": float, "debit_yoy": float | None, "spx": float | None,
    "spx_yoy": float | None, "ndx": float | None, "ndx_yoy": float | None, "debit_per_spx_yoy": float | None,
    "debit_per_ndx_yoy": float | None, "debit_per_spx": float | None, "baa_spread": float | None,
})


def fetch_finra() -> bytes:
    resp = requests.get(config.SOURCE_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=_HTTP_TIMEOUT)
    resp.raise_for_status()
    return bytes(resp.content)


def parse_finra(data: bytes) -> list[tuple[str, float, float]]:
    rows = openpyxl.load_workbook(io.BytesIO(data), data_only=True).worksheets[0].iter_rows(max_col=4, values_only=True)
    if next(rows, None) != HEADER:
        raise ValueError("unexpected FINRA header")
    parsed: list[tuple[str, float, float]] = []
    for a, b, c, d in rows:
        if not (isinstance(a, str) and _MONTH_RE.fullmatch(a)) or not all(type(v) in (int, float) and math.isfinite(v) for v in (b, c, d or 0)):
            raise ValueError(f"bad FINRA row: {a!r}")
        parsed.append((a, float(b), float(c) + float(d or 0)))
    parsed.sort()
    if len(parsed) < MIN_ROWS:
        raise ValueError(f"expected at least {MIN_ROWS} rows, got {len(parsed)}")
    nums = [int(m[:4]) * 12 + int(m[5:]) for m, _, _ in parsed]
    if nums != list(range(nums[0], nums[0] + len(nums))):
        raise ValueError("FINRA months must be unique and contiguous")
    return parsed


def fetch_closes(ticker: str) -> dict[str, float]:
    closes = yf.Ticker(ticker).history(period="max", interval="1mo")["Close"]
    out = {ts.strftime("%Y-%m"): float(c) for ts, c in closes.items() if 0 < c < float("inf")}
    if not out:
        raise ValueError(f"no valid {ticker} closes returned")
    return out


def fetch_baa() -> dict[str, float]:
    resp = requests.get(config.FRED_BAA_URL, timeout=_HTTP_TIMEOUT)
    resp.raise_for_status()
    rows = csv.reader(io.StringIO(resp.text))
    if next(rows, None) != ["observation_date", "BAA10YM"]:
        raise ValueError("unexpected FRED BAA10YM header")
    out: dict[str, float] = {}
    for row in rows:
        if len(row) < 2 or row[1] in ("", ".") or not _MONTH_RE.fullmatch(row[0][:7]):
            continue
        val = float(row[1])
        if math.isfinite(val):
            out[row[0][:7]] = val
    if not out:
        raise ValueError("no valid BAA10YM values returned")
    return out


def derive(
    finra: list[tuple[str, float, float]],
    spx: dict[str, float],
    baa: dict[str, float],
    ndx: dict[str, float],
) -> list[Month]:
    out: list[Month] = []
    base: float | None = None
    for month, debit, credit in finra:
        px, npx = spx.get(month), ndx.get(month)
        ago = out[-12] if len(out) >= 12 else None
        ago_px, ago_npx, yoy = (ago["spx"], ago["ndx"], debit / ago["debit"] - 1) if ago else (None, None, None)
        spx_yoy = px / ago_px - 1 if px is not None and ago_px is not None else None
        ndx_yoy = npx / ago_npx - 1 if npx is not None and ago_npx is not None else None
        if px is not None and base is None:
            base = debit / px
        out.append(Month(
            month=month, debit=debit, net_credit=credit - debit, debit_yoy=yoy, spx=px,
            spx_yoy=spx_yoy, ndx=npx, ndx_yoy=ndx_yoy,
            debit_per_spx_yoy=(1 + yoy) / (1 + spx_yoy) - 1 if yoy is not None and spx_yoy is not None else None,
            debit_per_ndx_yoy=(1 + yoy) / (1 + ndx_yoy) - 1 if yoy is not None and ndx_yoy is not None else None,
            debit_per_spx=100 * debit / px / base if px is not None and base is not None else None,
            baa_spread=baa.get(month),
        ))
    return out


def summary(rows: list[Month]) -> dict[str, object]:
    latest = rows[-1]
    return {"as_of": latest["month"], "latest": latest}


def compute() -> dict[str, object]:
    rows = derive(parse_finra(fetch_finra()), fetch_closes(config.SPX_TICKER), fetch_baa(), fetch_closes(config.NDX_TICKER))
    return {"rows": rows, **summary(rows)}
