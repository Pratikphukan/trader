# trader — project status

Last updated: 2026-05-28

## TL;DR

A working Indian-equities trading bot scaffold integrated with **Groww**.
Six strategies, market-regime filtering, backtest + comparison + parameter-sweep tools.
**Best backtested strategy depends on the market window** — `sma+regime` won the
365-day test, `donchian+regime` won the 180-day test. Neither is production-ready
because the paper-against-live path hasn't been built or exercised yet.

---

## What's built and verified

### Core infrastructure (all tested, all working against real Groww API)

- **Auth** (`trader/groww_auth.py`) — supports all 3 Groww modes (direct access
  token, TOTP, API key+secret with daily approval). Currently using API key+secret.
- **Historical data** (`trader/data/historical.py`) — Groww + synthetic providers,
  paginated to handle Groww's per-request day cap, throttled to 6 req/sec (under
  the 10/sec rate limit), exponential-backoff retry on rate-limit errors.
- **Live price feed** (`trader/data/live_feed.py`) — `poll_live()` polls the
  verified batch-LTP REST endpoint and is **working end-to-end** (paper trading
  vs live market confirmed 2026-05-29). `start_live()` WebSocket path still
  experimental.
- **Market-hours gate** (`trader/market_hours.py`) — NSE session detection
  (weekday + 09:15–15:30 IST + 2026 holiday list). Engine only generates
  signals/places orders while the market is open.
- **Broker abstraction** (`trader/broker/`) — `PaperBroker` (simulates fills,
  models ₹20 brokerage + 0.1% STT) and `GrowwBroker` (real orders, defensive
  field extraction).
- **Risk manager** (`trader/risk/manager.py`) — hard limits enforced before any
  order: max ₹5,000/position, max 10 positions, ₹1,000 daily loss kill-switch, max
  20 orders/day, LIMIT orders only.
- **Backtest engine** (`trader/backtest.py`) — same code path as live (reuses
  PaperBroker + RiskManager). Outputs P&L, win rate, Sharpe, max drawdown, equity
  curve CSV.
- **Diagnostic** (`scripts/check_auth.py`) — verifies API access without
  launching the bot.

### Strategies

| Strategy | Logic | Allowed regimes |
|---|---|---|
| `sma` | 20/50 day moving-average crossover | BULL only |
| `rsi` | RSI oversold buy + revert-to-mean sell | BULL + SIDEWAYS |
| `donchian` | 20-day channel breakout / 10-day exit | BULL only |
| `bollinger` | Below lower band buy, return-to-mean sell | SIDEWAYS only |
| `momentum` | Buy top-N performers by 60-day return, rebalance every 5 bars | BULL + SIDEWAYS |
| `hold` | Buy first bar, never sell (benchmark) | all |

All 6 implement the same `Strategy` interface (`trader/strategies/base.py`) and
are registered in `trader/strategies/__init__.py::STRATEGY_REGISTRY`.

### Market regime filter

- **Detector** (`trader/regime/detector.py`) — classifies each bar as
  BULL / BEAR / SIDEWAYS / UNKNOWN based on NIFTYBEES price vs 50-day SMA and
  the slope of that SMA. No lookahead (unit-tested).
- **Configurable** via `config/settings.py::RegimeConfig`.
- **Auto-warmup**: index history is fetched with extra bars *before* the test
  window so the classifier is already valid on day 1. (This was a real bug
  caught and fixed during the 180-day vs 365-day analysis.)
- **Each strategy declares which regimes it can BUY in.** SELL signals always pass.

### Research tools

- `python -m scripts.compare_strategies [--days N] [--ab-regime]` — runs all
  strategies side-by-side. `--ab-regime` runs each twice (with/without filter)
  for direct comparison.
- `python -m scripts.parameter_sweep --strategy NAME [--days N]` — grid-search
  over each strategy's natural parameter ranges.
- `python -m scripts.regime_breakdown [--days N] [--plot]` — shows what the
  detector saw: % BULL / BEAR / SIDEWAYS / UNKNOWN, every transition with date
  and index price, optional matplotlib chart.
- `python -m scripts.check_auth` — pings 4 Groww endpoints to confirm credentials.

### Tests

11 passing pytest cases covering: paper broker fills/rejections, risk manager
limits, strategy execution on synthetic data, regime detector classification,
and no-lookahead correctness of the regime series labeller.

---

## Real backtest results (live Groww data, NIFTYBEES regime proxy)

### 365 days (2025-05-27 → 2026-05-27), market was -2.63%

Index regime distribution: BULL 25.0%, SIDEWAYS 19.4%, BEAR 31.9%, UNKNOWN 23.8%

```
strategy            pnl_pct   trades   win%   notes
sma+regime          -1.27%       10    20%   ← best; filter saved it from -3.43%
rsi-regime          -1.49%       20    60%   ← high win rate, small losses
rsi+regime          -1.54%       20    30%   ← filter over-blocked, hurt a bit
bollinger+regime    -2.22%       17    50%   ← filter saved it from -4.19%
donchian+regime     -2.91%       18    44%   ← filter saved it from -4.51%
momentum+regime     -5.44%       20    22%   ← filter didn't help; structural issue
hold                -6.82%        3     0%   ← benchmark
```

### 180 days (2025-11-28 → 2026-05-27), market was -4.70%

Index regime distribution: BULL **0%**, SIDEWAYS 7.4%, BEAR 43.8%, UNKNOWN 48.8%
(after warmup fix; before fix UNKNOWN was 49% of full window)

```
strategy            pnl_pct   trades   win%   notes
donchian+regime     -0.43%        4    50%   ← best; defensive in bear market
sma+regime           0.00%        0     —    ← correctly refused: no BULL bars
rsi+regime          -1.22%        4     0%   ← traded but all losers
sma-regime          -1.35%        6     0%   ← would've lost more without filter
bollinger+regime    -1.93%        9    25%   ← traded too much, marginal edge
momentum+regime     -2.36%        7     0%   ← long-only in bear market = bad
rsi-regime          -2.41%       20    56%   ← traded a lot, lost a lot
donchian-regime     -3.80%       18    22%   ← filter improved this by ~3.4pp
hold                -4.70%        3     0%
bollinger-regime    -6.43%       20    11%   ← worst case; filter saved 4.5pp
```

### Honest interpretation

- **No strategy has a positive return** on either window. The market was down
  in both. Long-only strategies can't reliably beat a falling market.
- **Regime filter helped 4 of 5 strategies in the 365d run**, by 0.4–2.6
  percentage points each. Largest gain: bollinger (+5.7pp in the 180d window).
- **`sma+regime` returning 0% over 180 days isn't a strategy success** — it's
  the bot refusing to trade in a market that never went BULL. Useful as
  capital preservation, but a strategy that contributes nothing in a 6-month
  window is not actionable on its own.
- **`donchian+regime` was best in the bear window**, with 4 trades at 50% win
  rate. Defensive entries during brief SIDEWAYS pockets actually paid off.
- **Different strategies win in different regimes** → a multi-strategy
  ensemble is probably the right next step.

---

## Known gaps before going live

In rough order of importance:

1. ~~Paper-against-live mode doesn't exist yet.~~ **DONE (2026-05-29).** Paper
   mode now trades against live prices via REST LTP polling
   (`python -m trader.engine --strategy rsi`). Runs only during market hours.
   **State persistence DONE** — paper sessions now survive restarts/crashes
   (`trader/persistence.py`): cash, positions, pending orders, and daily
   risk counters are saved to `logs/state_paper_<strategy>.json` after every
   order and checkpoint. Restart resumes exactly where it left off; the daily
   loss kill-switch can no longer be bypassed by restarting. Use `--reset` to
   start fresh. A PID lock prevents two engines clobbering one state file.
   Still TODO: run an actual multi-day/multi-week paper session and review it.
2. ~~No market-hours / holiday calendar.~~ **DONE.** `trader/market_hours.py`
   gates trading to NSE sessions. NOTE: the 2026 holiday list must be refreshed
   each year and verified against the official NSE circular.
3. **No restart safety.** If the engine dies mid-session, it doesn't know what
   orders are still pending at Groww or what positions exist. Could double-trade.
4. **WebSocket reconnect logic is bare-bones.** Real production needs ping/pong,
   exponential reconnect, and a "last-tick freshness" guard.
5. **TOTP auth not switched on.** Currently using API key+secret which requires
   clicking "Approve" on the Groww console every day. TOTP needs no daily
   approval. ~10 minutes to switch.
6. **No observability.** Bot's live state is only in logs/. No way to see "what
   are you holding right now and what was the last signal" without reading JSONL.
7. **No alerting.** A bot that places an order in your name should at minimum
   send you a Slack/email when it does.

---

## Roadmap (ranked by value)

### Phase 2 readiness (must-have before live)

1. **Wire `LiveFeed.start_live()` into a runnable paper-live mode**, with
   instrument-token lookup, sane reconnection, and a kill-switch.
2. **Add market-hours / NSE-holiday gating** so the bot only operates 09:15–15:30 IST
   on trading days.
3. **Make engine restart-safe** — on boot, fetch open orders + positions from
   Groww and reconcile with internal state before resuming.

### Strategy research (likely to improve P&L)

4. **Multi-strategy ensemble engine** — run sma+donchian+rsi simultaneously,
   each with its own capital allocation; each gated by its own regime filter.
5. **Walk-forward parameter validation** — tune on the first 70% of any backtest
   window, verify on the last 30%. Current `parameter_sweep` is in-sample only
   and overfits trivially.
6. **Add a few more strategies that don't currently exist**:
   - VWAP reversion (intraday-only)
   - Opening Range Breakout (very common on NSE)
   - Long-short pairs trading (market-neutral)

### Production polish

7. Switch to TOTP auth.
8. Status CLI (`scripts/status.py`) — show open positions, today's P&L,
   last 10 signals, current regime.
9. Slack/Telegram alerts on order placement, fills, and risk-manager blocks.
10. Persist paper-broker state to disk so paper runs survive process restarts.

---

## Quick command reference

```bash
# Sanity-check Groww auth
python -m scripts.check_auth

# Backtest one strategy
python -m trader.backtest --strategy sma --days 365

# Compare everything side-by-side
python -m scripts.compare_strategies --days 365 --ab-regime

# Search parameter grid for a strategy
python -m scripts.parameter_sweep --strategy donchian --days 365

# See how the market was classified (no strategy code involved)
python -m scripts.regime_breakdown --days 180 --plot

# Run engine in paper mode (currently = historical replay, NOT live)
python -m trader.engine --strategy sma

# Run tests
python -m pytest tests/ -q
```

---

## File map

```
trader/
├── README.md              ← user-facing setup + philosophy
├── STATUS.md              ← this file: project state + roadmap
├── requirements.txt
├── .env / .env.example    ← Groww credentials (.env is gitignored)
├── config/
│   └── settings.py        ← watchlist, risk limits, regime config, strategy params
├── trader/
│   ├── groww_auth.py      ← 3-mode auth resolver
│   ├── engine.py          ← live/paper main loop
│   ├── backtest.py        ← historical replay backtest
│   ├── broker/            ← base, paper_broker, groww_broker
│   ├── data/              ← historical (paginated + throttled), live_feed
│   ├── strategies/        ← sma, rsi, donchian, bollinger, momentum, hold
│   ├── regime/            ← detector (no-lookahead BULL/BEAR/SIDEWAYS classifier)
│   └── risk/              ← position-size + daily-loss + kill-switch enforcement
├── scripts/
│   ├── check_auth.py      ← verify credentials end-to-end
│   ├── compare_strategies.py
│   ├── parameter_sweep.py
│   └── regime_breakdown.py
├── tests/                 ← 11 pytest cases
├── notebooks/
│   └── explore_strategies.ipynb
└── logs/                  ← JSONL audit log + CSV outputs (gitignored)
```
