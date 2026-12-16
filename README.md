# Gambler's Terminal

One FastAPI app: a landing page mounting each tool as a self-contained **module**
(`modules/<slug>/` exposing `MODULE`) — one port, shared auth, Swagger at `/docs`.

| Module | URL | What |
|---|---|---|
| P/E Monitor | `/pe-monitor` | Forward & TTM P/E watchlist. |
| Pyramiding Calculator | `/averaging-calc` | Shares to add to move a position's P/L% to a target. |
| Margin Debt | `/margin-debt` | FINRA monthly margin debt vs. S&P 500, Nasdaq-100, and Baa–10Y spreads. |
| CFTC COT | `/cot` | Weekly CFTC TFF Leveraged Funds & Asset Manager positioning in E-mini S&P 500 and Nasdaq-100. |
| Crypto Tracker | `/crypto-tracker` | Multi-asset crypto portfolio TWR / MWR / CAGR from on-chain flows. |

## Run

```bash
uv sync --locked --no-dev
cp config.sample.toml config.toml
cp modules/pe_monitor/config.sample.toml modules/pe_monitor/config.toml
cp modules/crypto_tracker/portfolio.sample.csv modules/crypto_tracker/portfolio.csv
uv run --no-sync python -m core --config config.toml
```

`--config` is mandatory (or `GAMBLERS_TOOLBOX_CONFIG`). It holds only shared concerns
(`host`, `port`, `secret_key`, `auth_tokens`, `enable_schedulers`, `instance_label`); modules keep their
own. Schedulers run in-process — run one worker (or `enable_schedulers = false` on
extra replicas).

**Auth** is off until `auth_tokens` is set (then a strong `secret_key` is required);
open `?token=<uuid>` once for a cookie. **Add a module**: drop a package under
`modules/` exposing `MODULE`.


## Environment

- Regenerate `uv.lock` and update `./.venv` after editing `pyproject.toml`:
```bash
uv sync
```

- Deploy to a new server
```bash
git pull
uv sync --locked --no-dev
```

- run `pytest`
```bash
uv run --locked pytest
```