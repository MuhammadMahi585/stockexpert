# StockExpert Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and test the part that decides whether StockExpert works: data download, quality checks, rankings, backtest, database and daily job.

**Architecture:** A Python package turns daily prices into signals, scores and top-10 lists using pure functions. A backtest reuses those same functions, so tested and live results cannot differ. A thin outer layer talks to EODHD and Supabase.

**Tech Stack:** Python 3.12, uv, pandas, NumPy, PyArrow, httpx, psycopg 3, pytest, Ruff, Supabase (Postgres), GitHub Actions.

**Spec:** `docs/03-design.md`, approved by the owner on 27 December 2026.

## Where this plan fits

The design covers several separate pieces, so each gets its own plan.

| Plan | Design stages | Written when |
|---|---|---|
| Diagrams and Figma screens | 2 | Next; can run beside this plan |
| **Core (this document)** | 3, 4, 5 | Now |
| API and website | 6 | After the go/no-go result and approved screens |
| Machine-learning version | 7 | Only after version 1 has a result |
| Deployment guide and launch | 8 | Last |

The owner runs stage 1, the free data test (`tools/check-data.mjs`). Tasks 1-9 need only made-up data. **Task 10 needs a PASS and a paid month.**

**Progress:** Tasks 1 and 2 are done. Tasks 3 and 4 can be built as written. Tasks 5 to 9 include the approved version 3 additions listed under "Version 3 additions".

## Global Constraints

- Automated tests use made-up data only. Never commit `.env`, `data/` or any EODHD data. The GitHub repository must be private.
- Never print or log a URL containing `api_token`.
- Eligible: ordinary share; median traded value >= PKR 10,000,000 over 60 trading days; traded on >= 95% of the last 60 days; >= 130 days of history (1-month) or >= 252 (12-month).
- Horizons: 20 and 252 trading days. List size: at most 10.
- Costs: 0.5% each way. Tax reported separately.
- Returns use adjusted prices. Traded value uses unadjusted close x volume.
- A trading day is a date on which more than half of active stocks have a bar.
- The daily job downloads the last 430 calendar days (more after a long outage) for every stock; full history weekly.
- The 12-month list is never better than `LIMITED_EVIDENCE`.
- Picks can never be updated or deleted.

## Review Focus

1. **Market holiday:** no new prices is normal. Exit successfully, create no picks, raise no alarm. (Task 9)
2. **HTTP 200 with an error message or HTML instead of prices:** treat as a failed download, never as "no data". (Task 3)
3. **Suspended stock repeating its last price with zero volume:** must not look like a calm, low-risk pick. (Task 4)
4. **Renamed ticker, such as ENGRO to ENGROH:** the short new history makes it ineligible; it must not crash or be joined automatically. (Task 4)
5. **Job stopped halfway and run again:** one complete list, no duplicates. (Task 8)

## File Structure

```
jobs/model/
  pyproject.toml
  src/stockexpert/
    config.py       fixed settings from the design
    sample.py       made-up market for tests
    eodhd.py        the only file that contacts EODHD
    quality.py      data checks and trading calendar
    universe.py     which stocks are eligible
    signals.py      raw signals
    ranking.py      scores, risk, reasons, top 10
    trading.py      entry, exit, costs, locked days
    backtest.py     test periods, comparisons, status
    store.py        the only file that writes to the database
    daily.py        daily job
    cli.py          commands
  tests/
supabase/migrations/0001_core.sql
.github/workflows/ci.yml
.github/workflows/daily.yml
```

Shared data shape, called **bars**: a DataFrame with `symbol, date, open, high, low, close, adjusted_close, volume`, one row per stock per day, sorted by symbol then date. `date` is `datetime64[ns]` at midnight.

---

### Task 1: Project, settings and CI

**Files:** Create `jobs/model/pyproject.toml`, `src/stockexpert/config.py`, `.github/workflows/ci.yml`, `tests/test_config.py`

**Interfaces:**
- Produces: frozen dataclass `Settings` and the instance `SETTINGS`; `Horizon = Literal["1m", "12m"]`; `HORIZON_DAYS: dict[Horizon, int]`

- [ ] **Step 1:** Check the tools with `git --version`, `uv --version` and `docker --version`. If uv is missing, ask the owner to install it from docs.astral.sh/uv. Docker is optional; database tests can run on GitHub.
- [ ] **Step 2:** Run `git init -b main` in `stockexpert`. Confirm `git status --ignored` lists `.env` and `data/` as ignored **before** the first commit.
- [ ] **Step 3:** Write the failing test:

```python
def test_settings_match_design():
    s = SETTINGS
    assert HORIZON_DAYS == {"1m": 20, "12m": 252}
    assert (s.top_n, s.min_traded_value, s.liquidity_days) == (10, 10_000_000, 60)
    assert (s.min_traded_share, s.min_history) == (0.95, {"1m": 130, "12m": 252})
    assert (s.cost_per_side, s.download_days) == (0.005, 430)
    assert s.price_limit == 0.10 and s.price_limit_min_pkr == 1.0
    for weights in s.weights.values():
        assert sum(weights.values()) == pytest.approx(1.0)
```

- [ ] **Step 4:** Implement `config.py`. Weights use these names:
  - `1m`: `mom_3m` .30, `rel_1m` .20, `near_high` .20, `vol_trend` .15, `low_vol_60` .15
  - `12m`: `mom_12m` .40, `above_200d` .20, `low_vol_252` .20, `small_drawdown` .20
  - The PKR 1 minimum price limit is an assumption. Check it against PSX's circuit-breaker rules before Task 10.
- [ ] **Step 5:** Write `ci.yml`, run on every push: `uv sync --locked`, `ruff format --check`, `ruff check`, `pytest`, a secret scan (gitleaks) and `pip-audit`. Include a Postgres service and set `TEST_DATABASE_URL`. Use only `contents: read` permission.
- [ ] **Step 6:** Run `uv run pytest`. Expected: 1 passed. Commit `chore: set up model project and CI`.

### Task 2: Made-up market

**Files:** Create `sample.py`, `tests/test_sample.py`

**Interfaces:**
- Produces: `make_bars(n_symbols: int = 30, n_days: int = 600, seed: int = 7, drift: dict[str, float] | None = None) -> pd.DataFrame`. Symbols are `S000`, `S001`, and so on. `drift` is an extra daily return per symbol.

- [ ] **Step 1:** Write failing tests:

```python
def test_same_seed_same_data():
    assert_frame_equal(make_bars(seed=1), make_bars(seed=1))

def test_bars_are_valid():
    b = make_bars()
    assert (b.low <= b[["open", "close"]].min(axis=1)).all()
    assert (b.high >= b[["open", "close"]].max(axis=1)).all()
    assert not b.duplicated(["symbol", "date"]).any()
    assert b.date.dt.dayofweek.max() <= 4

def test_drift_creates_a_winner():
    b = make_bars(drift={"S000": 0.004})
    growth = b.groupby("symbol").adjusted_close.agg(lambda x: x.iloc[-1] / x.iloc[0])
    assert growth.idxmax() == "S000"
```

- [ ] **Step 2:** Implement as a seeded random walk with daily moves limited to 9% and traded value above PKR 10 million. Run the tests and commit `test: add made-up market generator`.

### Task 3: EODHD download and quality checks

**Files:** Create `eodhd.py`, `quality.py`, `tests/test_eodhd.py`, `tests/test_quality.py`

**Interfaces:**
- Produces:
  - `class DownloadError(Exception)`
  - `class EodhdClient(api_key: str, http: httpx.Client | None = None)` with `list_symbols(delisted: bool = False) -> pd.DataFrame` (`symbol, name, type, active`) and `get_bars(symbol: str, start: date) -> pd.DataFrame`
  - `trading_days(bars: pd.DataFrame) -> pd.DatetimeIndex`
  - `@dataclass Quality(errors: list[str], warnings: list[str])` with property `ok: bool`, true when there are no errors
  - `check_bars(bars: pd.DataFrame, previous_count: int | None) -> Quality`

- [ ] **Step 1:** Write failing client tests with `httpx.MockTransport`:
  - `test_html_reply_is_an_error`: a 200 reply of `<html>` raises `DownloadError`
  - `test_error_object_is_an_error`: a 200 reply of `{"message": "x"}` raises `DownloadError`
  - `test_retries_then_succeeds`: replies 500, 500, then 200 return data after 3 calls
  - `test_limit_is_not_retried`: a 402 raises after 1 call
  - `test_key_never_in_error`: with key `SECRET`, `"SECRET" not in str(error)` for every failure above
  - `test_empty_history_is_allowed`: `[]` returns an empty frame with the bars columns
- [ ] **Step 2:** Implement the client. Retry only timeouts, 429 and 5xx, at most 3 attempts.
- [ ] **Step 3:** Write failing quality tests. Each starts from `make_bars()` and breaks one thing:

| Test | Change | Expected |
|---|---|---|
| `test_clean` | none | `ok`, no warnings |
| `test_duplicate` | repeat one row | error |
| `test_bad_price` | one close = 0 | error |
| `test_high_below_low` | swap them on one row | error |
| `test_stock_count_drop` | 30 stocks, `previous_count=40` | error (falls more than 10%) |
| `test_large_move` | one adjusted close +30% | warning naming the stock |
| `test_missing_days` | remove 5% of one stock's days | warning naming the stock |

- [ ] **Step 4:** Implement `quality.py`. Large move means above 15%; missing days means above 2%. Run the tests and commit `feat: download and check prices`.

### Task 4: Eligible stocks

**Files:** Create `universe.py`, `tests/test_universe.py`

**Interfaces:**
- Consumes: `trading_days`
- Produces: `eligible(bars: pd.DataFrame, securities: pd.DataFrame, as_of: pd.Timestamp, horizon: Horizon) -> pd.DataFrame`, indexed by symbol with `eligible: bool` and `reason: str` (empty when eligible)

- [ ] **Step 1:** Write failing tests asserting the exact reason:

| Case | Reason |
|---|---|
| type is not `Common Stock` | `not an ordinary share` |
| median traded value 9,999,999 | `too little trading` |
| median traded value 10,000,000 | eligible |
| zero volume on 4 of the last 60 days | `not traded often enough` |
| zero volume on 3 of the last 60 days | eligible |
| suspended: price repeated, zero volume for 60 days | not eligible |
| renamed stock with 40 days of history | `not enough history` |
| 200 days of history | eligible for `1m`, not for `12m` |
| no bar on `as_of` | `no price today` |

- [ ] **Step 2:** Add `test_future_rows_ignored`: results are identical when bars after `as_of` are added.
- [ ] **Step 3:** Implement, checking reasons in this order: type, price today, history, trading frequency, traded value. The type text must match what EODHD returns for Karachi; confirm it from `data/eodhd/active.json` once stage 1 has run. Run the tests and commit `feat: choose eligible stocks`.

### Task 5: Signals and ranking

**Files:** Create `signals.py`, `ranking.py`, `trading.py` (only `locked_days` for now), `tests/test_signals.py`, `tests/test_ranking.py`

**Interfaces:**
- Consumes: `eligible`, `SETTINGS`
- Produces:
  - `locked_days(bars: pd.DataFrame) -> pd.DataFrame`, columns `symbol, date, open_up, close_up, close_down` (booleans). Limit = previous close x 10%, or PKR 1 if larger. Locked means within 0.5% of the previous close from that limit
  - `compute_signals(bars: pd.DataFrame, as_of: pd.Timestamp, symbols: list[str], horizon: Horizon) -> pd.DataFrame`, indexed by symbol, one column per weight name, higher is always better
  - `rank_stocks(bars: pd.DataFrame, securities: pd.DataFrame, as_of: pd.Timestamp, horizon: Horizon) -> pd.DataFrame`, columns `symbol, rank, score, risk, reasons, signals`, sorted by rank
  - `top_picks(ranked: pd.DataFrame) -> pd.DataFrame`, at most 10 rows

Exact signals, where `P` is adjusted close and `P[-n]` is n trading days before `as_of`:

| Signal | Formula |
|---|---|
| `mom_3m` | `P[-5] / P[-63] - 1` |
| `rel_1m` | 21-day return minus the mean 21-day return of eligible stocks |
| `near_high` | `P / max(P)` over up to 252 days |
| `vol_trend` | mean volume over 20 days / mean volume over 60 days |
| `low_vol_60`, `low_vol_252` | minus the standard deviation of daily returns |
| `mom_12m` | `P[-21] / P[-251] - 1` (fits the 252-day minimum) |
| `above_200d` | `P / mean(P over 200 days) - 1` |
| `small_drawdown` | minus the largest peak-to-low fall over 252 days |

- [ ] **Step 1:** Write failing signal tests: one hand-calculated value per signal on a short price list, plus the most important test in the project:

```python
@pytest.mark.parametrize("horizon", ["1m", "12m"])
def test_future_prices_never_change_a_score(horizon):
    bars = make_bars(n_days=600)
    as_of = trading_days(bars)[400]
    changed = bars.copy()
    changed.loc[changed.date > as_of, ["open", "high", "low", "close", "adjusted_close"]] *= 3
    past = bars[bars.date <= as_of]
    a, b, c = (rank_stocks(x, SECURITIES, as_of, horizon) for x in (bars, changed, past))
    assert_frame_equal(a, b)
    assert_frame_equal(a, c)
```

- [ ] **Step 2:** Implement `compute_signals`.
- [ ] **Step 3:** Write failing ranking tests:
  - the strongest-drift stock ranks 1 in `1m`
  - every score is from 0 to 100, and the best score is higher than the worst
  - equal scores are ordered by symbol, so results repeat exactly
  - 6 eligible stocks give 6 picks; 0 eligible stocks give an empty frame, not an error
  - risk splits into thirds by 60-day volatility
  - a stock locked at its limit in the last 5 days is `High`
  - `reasons` holds the two signals adding most to the score, as plain text
- [ ] **Step 4:** Implement: percentile rank of each signal, weighted sum, then percentile rank of that sum x 100. Reason texts:

```python
REASONS = {
    "mom_3m": "Strong 3-month trend", "rel_1m": "Stronger than the average stock this month",
    "near_high": "Close to its 52-week high", "vol_trend": "Trading volume is rising",
    "low_vol_60": "Steady recent price", "mom_12m": "Strong 12-month trend",
    "above_200d": "Above its 200-day average", "low_vol_252": "Steady price over the year",
    "small_drawdown": "Small falls over the year",
}
```

- [ ] **Step 5:** Run the tests and commit `feat: score and rank stocks`.

### Task 6: Realistic trading

**Files:** Modify `trading.py`; create `tests/test_trading.py`

**Interfaces:**
- Consumes: `locked_days` from Task 5
- Produces:
  - `@dataclass Trade(symbol: str, status: Literal["closed", "open", "not_bought", "ended_early"], entry_date, entry_price, exit_date, exit_price, net_return)`; unavailable values are `None`
  - `simulate(bars: pd.DataFrame, symbols: list[str], as_of: pd.Timestamp, days: int, cost: float = SETTINGS.cost_per_side) -> list[Trade]`

Rules:
- Buy at the adjusted open (`open * adjusted_close / close`) on the first trading day after `as_of`. If it opens locked up, the result is `not_bought`.
- Sell at the adjusted close on trading day `days` after `as_of`. If locked down, sell on the next day it is not.
- `net_return = exit * (1 - cost) / (entry * (1 + cost)) - 1`
- If the stock's prices end first, sell at its last close and mark `ended_early`.

- [ ] **Step 1:** Write failing tests:
  - bought at 100 and sold at 110 gives `110 * .995 / (100 * 1.005) - 1`
  - an entry on `as_of` itself never happens
  - a locked-up open gives `not_bought`
  - two locked-down days delay the sale by exactly two days
  - a delisted stock gives `ended_early`, and its loss is included
  - a 2-for-1 split during the holding period produces no false loss
  - too few future days gives `open`
- [ ] **Step 2:** Implement, run all tests, and commit `feat: simulate realistic trades`.

### Task 7: Backtest and status

**Files:** Create `backtest.py`, `tests/test_backtest.py`

**Interfaces:**
- Consumes: `rank_stocks`, `top_picks`, `simulate`
- Produces:
  - `Status = Literal["PASSED", "NOT_YET_PROVEN", "FAILED", "LIMITED_EVIDENCE"]`
  - `@dataclass Result(horizon, periods: pd.DataFrame, by_year: pd.DataFrame, total_return, average_stock_return, momentum_return, random_wins: int, double_cost_excess: float, ended_early: int)`. `periods` has `as_of, year, strategy, average_stock, momentum`
  - `run_backtest(bars, securities, horizon: Horizon, final_exam: bool = False, seed: int = 7) -> Result`
  - `decide_status(horizon: Horizon, main: Result, exam: Result | None) -> Status`

Rules:
- One list every 20 trading days (`1m`) or 252 (`12m`), so periods never overlap.
- A period's return is the mean across its bought stocks; `not_bought` earns 0, as unused cash.
- The average stock is every eligible stock that day, using the same trading rules and costs. Momentum is the top 10 by `mom_3m`.
- Random: 100 trials of 10 random eligible stocks per period. `random_wins` counts trials the strategy beats on total return.
- The last 252 trading days are the final exam. Main-test holding periods must end before it starts.
- Version 1 learns nothing, so "walk forward" here means year-by-year evaluation with fixed weights. The machine-learning plan adds training and the gap.

Status for `1m`:
- `PASSED`: total return beats the average stock; beats it in at least 60% of years; `random_wins >= 95`; `double_cost_excess > 0`; the exam also beats the average stock.
- `FAILED`: total return does not beat the average stock, or the exam was run and does not.
- `NOT_YET_PROVEN`: anything else, including fewer than 5 test years *(minimum chosen here)*.

`12m` returns `FAILED` if it does not beat the average stock, otherwise `LIMITED_EVIDENCE`.

- [ ] **Step 1:** Write failing tests:
  - `test_finds_a_real_edge`: with five drifting stocks in 40, the strategy beats the average stock and `random_wins >= 95`
  - `test_no_edge_in_noise`: over 20 seeds with no drift, at most 4 results have `random_wins >= 95` (about 1 is expected by luck)
  - `test_periods_do_not_overlap` and `test_main_stops_before_exam`
  - `test_higher_cost_lowers_return`
  - one `decide_status` test per rule, changing a single value from a passing result, including exactly 60% of years and exactly 95 wins
  - `test_twelve_month_never_passes`
- [ ] **Step 2:** Implement. Calculate each period's trades once and reuse them for the random trials, so the test suite stays under a minute.
- [ ] **Step 3:** Run the tests and commit `feat: backtest and status rule`.

### Task 8: Database

**Files:** Create `supabase/migrations/0001_core.sql`, `store.py`, `tests/test_store.py`

**Interfaces:**
- Consumes: ranked frames and `Trade`
- Produces: `class Store(dsn: str)` with
  - `save_prices(bars: pd.DataFrame) -> None` (insert or update; keeps 5 years)
  - `save_securities(securities: pd.DataFrame) -> None`
  - `publish(as_of: date, horizon: Horizon, version: str, ranked: pd.DataFrame, picks: pd.DataFrame) -> bool`, false if that list already exists
  - `open_picks() -> pd.DataFrame` and `save_results(results: pd.DataFrame) -> None`
  - `start_job(as_of: date) -> int` and `finish_job(job_id: int, status: str, problems: list[str]) -> None`
  - `last_stock_count() -> int | None` and `last_published(horizon: Horizon) -> date | None`
  - `save_backtest(version: str, result: Result, status: Status) -> None`, which also updates the status in `model_versions`

Migration rules:
- The nine tables named in section 5 of the design. `ranking_runs` is unique on `(as_of, horizon, model_version)`; `daily_prices` has the key `(symbol, date)`.
- Row-level security is on for all nine tables with **no policies**, so browser keys can read nothing.
- A trigger on `picks` raises `picks cannot be changed` on update, delete and truncate.

- [ ] **Step 1:** Write failing tests. They run when `TEST_DATABASE_URL` is set, and CI must fail if they are skipped:
  - publishing twice returns `True`, then `False`, leaving one run and 10 picks
  - an error after rankings but before picks leaves no rows; running again gives one complete list
  - updating, deleting or truncating `picks` raises the message above
  - a role with only `SELECT` permission sees 0 rows in every table
  - saving the same prices twice leaves the same row count and the newer adjusted price
- [ ] **Step 2:** Write the migration and implement `Store`. `publish` uses one transaction.
- [ ] **Step 3:** Run the tests and commit `feat: store rankings safely`.

### Task 9: Daily job

**Files:** Create `daily.py`, `cli.py`, `.github/workflows/daily.yml`, `tests/test_daily.py`

**Interfaces:**
- Consumes: everything above
- Produces: `run_daily(client, store, today: date, version: str) -> Literal["published", "no_new_day", "already_done", "bad_data"]`; commands `stockexpert daily`, `stockexpert history` and `stockexpert backtest --horizon 1m|12m [--final-exam]`

- [ ] **Step 1:** Write failing tests with a fake client and store:

| Test | Expected |
|---|---|
| normal day | `published`, both horizons |
| holiday: newest date is before `today` and already published | `no_new_day`, no picks, job marked successful |
| run twice: newest date is `today` and already published | second is `already_done` |
| quality error | `bad_data`, no picks, problem saved |
| 4% of downloads fail | `published`, failures listed as warnings |
| 6% of downloads fail | `bad_data` |
| newest date is not published and is more than one weekday old | `bad_data`, no picks |
| older picks have new prices | results updated |

- [ ] **Step 2:** Implement. The limit for failed downloads is 5%. `bad_data` exits with code 1 so GitHub sends an alert; the other results exit with 0.
- [ ] **Step 3:** `history` writes one compressed Parquet file to `data/`, uploads it to a private Supabase bucket, and runs weekly.
- [ ] **Step 4:** `--final-exam` writes its result to `docs/results/` with the version name, and refuses to run again for the same version.
- [ ] **Step 5:** Write `daily.yml`: manual start, 16:00 UTC Monday-Friday (21:00 in Pakistan), and a retry at 03:00 UTC Tuesday-Saturday. Allow one run at a time. Secrets: `EODHD_API_KEY`, `DATABASE_URL`, and the Supabase storage key.
- [ ] **Step 6:** Run all tests and commit `feat: add daily job`.

### Task 10: Real data and go/no-go

**Needs:** stage 1 PASS; Tasks 1-9 finished; a paid EODHD month; EODHD's answer on keeping data after cancelling.

**Files:** Create `docs/05-backtest-report.md`

- [ ] **Step 1:** The owner creates a free Supabase project, and puts the database address in `.env`. Check current free-tier limits first.
- [ ] **Step 2:** Run `stockexpert history`. Record stock counts, first dates and quality warnings. Compare 10 random stock-days with PSX by hand.
- [ ] **Step 3:** Count delisted stocks by the year their prices end. If any test year has none, the report must state that results are probably too optimistic.
- [ ] **Step 4:** Run both backtests once with the design's weights. **Do not adjust weights to improve the result.** Any change becomes a new version, and the report lists every version tried.
- [ ] **Step 5:** Fix the version, then run the final exam once.
- [ ] **Step 6:** Write the report: yearly results, all comparisons, status, warnings and a clear recommendation.
- [ ] **Step 7:** Stop. The owner decides: continue with predictions, or switch to a plain screener.

## Version 3 additions

Spec: `07-version-3-rules.md`. These extend the tasks above; where they differ, these win.

| Task | Addition | Tests that prove it |
|---|---|---|
| 4 | `securities` gains `sector`; a missing sector is `Unknown` | long list treats `Unknown` as one sector |
| 5 | `rank_stocks` gains `caution`, the weakest signal as plain text. `locked_days` gains `open_down` | weakest signal is named |
| 5b | `market.py`: `average_index(bars) -> Series`, `market_signal(bars, as_of) -> MarketSignal | None` with `level` (`invest`, `slow`, `wait`), `good` and `checks`. None under 200 days of history | every count from 0 to 5; future prices ignored |
| 7b | `plan.py`: `PlanRules` (`SHORT`, `LONG`), `PlanState`, `decide`, `advance`, `run_plan`. One engine for the past-data test and the daily job, so what is tested is what is shown | stop, gap down, locked at limit, skipped high opening, time limit, cooling off, halved and stopped buying, three-part buying, review, 25% exit, sector limit, cash never negative, no future prices |
| 7c | `compare_rules(bars, securities, plan) -> DataFrame`: each plan with and without stops and the market signal, against the average share | one row for each variant; a rule is kept only if return after costs is higher |
| 7 | If the short plan does not beat the average share, status is at most `NOT_YET_PROVEN` | one test |
| 8 | Tables `plan_states`, `plan_actions`, `market_signals` with the same access rules | same access tests |
| 9 | The daily job advances both plans one trading day at a time and saves lists, signal, plans and actions together | missed days are replayed; a second run changes nothing |

Built with the website, not here: `holdings` and sell answers, picture reader, `shariah_status`, headlines (their sources' terms must be read first).

## Changes after the code review and the real data check

**Real data (27 December 2026).** The free check passed: 100 of 100 KSE-100 shares had complete, correct closing prices. But the provider's `adjusted_close` left out many splits and dividends. It was more than 0.5% wrong for 54 of the 100 shares and more than 5% wrong for 16. The program now calculates its own adjusted price from the provider's separate split and dividend lists. After that, one close out of about 24,700 was outside the PSX daily limit (NATF, 10 March 2026).

**Rules added after the review**

- The newest day is used only when at least 80% of the usual number of shares have a price.
- A day without trading takes its close as open, high and low. Other broken rows are left out with a warning; more than 1% broken rows stops the day.
- A pick that was bought can never become "not bought", and nothing is decided about a share whose download failed.
- The day waits when a share that a plan holds or has ordered could not be downloaded.
- A blocked sale is tried again every day. A sale at the 20-day limit is announced the evening before.
- After a safety exit, the long plan keeps that place empty until the next review.
- The long plan starts only when at least 5 sectors are known.
- The average share holds only shares that could be ranked, chosen again at the plan's own pace.
- A list published after the market opened is marked `late`.
- No new prices for more than 5 weekdays is an error.

**Open points before the past-data test (Task 10)**

- The provider says that shares delisted before 2018 have prices only, without splits and dividends. The test period must allow for this.
- Rights issues are not in the split or dividend lists.
- The past daily price limits of PSX must be confirmed for the years tested.

## Testing

| Kind | What it covers | Where |
|---|---|---|
| Unit | Each module alone | `tests/test_*.py` |
| Integration | Real database: access rules, publishing, daily job writing to it | `tests/integration/` |
| System | The whole program from the command line with a fake price server: download, publish, second run, holiday, broken data | `tests/system/` |
| User | Steps the owner follows on the finished screens | `docs/08-user-test.md` |

## Design coverage

| Design section | Task |
|---|---|
| 4 Daily job | 8, 9 |
| 5 Data rules and tables | 3, 4, 8 |
| 6 Version 1 score and risk | 5 |
| 7 Proof and status rule | 6, 7, 10 |
| 8 Security | 1, 3, 8 (sign-in is in the website plan) |
| 9 Testing and CI | 1 and every task |
| 3 Screens, 6 Version 2 | Later plans |
