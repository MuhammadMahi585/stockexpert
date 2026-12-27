"""One daily run: download, check, rank, move the plans forward, publish and follow results."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd

from stockexpert.config import HORIZON_DAYS, SETTINGS
from stockexpert.eodhd import DownloadError, EodhdClient
from stockexpert.plan import PLANS, Market, continue_plan
from stockexpert.quality import check_bars, trading_days
from stockexpert.store import RESULT_COLUMNS, Day, Store
from stockexpert.trading import simulate

Outcome = Literal["published", "no_new_day", "already_done", "bad_data"]
DOWNLOADS_AT_ONCE = 8


class BadData(Exception):
    """The data cannot be trusted, so nothing is published."""


def download(
    client: EodhdClient, symbols: list[str], start: date
) -> tuple[pd.DataFrame, list[str]]:
    """Prices of all symbols, and the symbols that failed."""

    def get(symbol: str) -> pd.DataFrame | None:
        try:
            return client.get_bars(symbol, start)
        except DownloadError:
            return None

    with ThreadPoolExecutor(DOWNLOADS_AT_ONCE) as pool:
        frames = list(pool.map(get, symbols))
    failed = [s for s, f in zip(symbols, frames, strict=True) if f is None]
    if len(failed) > SETTINGS.max_failed_downloads * len(symbols):
        raise BadData(f"{len(failed)} of {len(symbols)} downloads failed: {', '.join(failed[:20])}")
    good = [f for f in frames if f is not None and len(f)]
    if not good:
        raise BadData("no prices were downloaded")
    return pd.concat(good, ignore_index=True), failed


def run_daily(client: EodhdClient, store: Store, today: date, version: str) -> Outcome:
    job = store.start_job(today)
    problems: list[str] = []
    try:
        outcome, count = _run(client, store, today, version, problems)
    except (BadData, DownloadError) as error:
        store.finish_job(job, "bad_data", [str(error), *problems])
        return "bad_data"
    except Exception as error:
        # Only the type: a message could hold a database address.
        store.finish_job(job, "error", [type(error).__name__, *problems])
        raise
    store.finish_job(job, outcome, problems, count)
    return outcome


def _run(client, store, today, version, problems) -> tuple[Outcome, int]:
    listed = client.list_symbols()
    picks = store.open_picks()
    plans = {name: store.plan_state(version, name) for name in PLANS}
    # Shares we follow stay in the download even after they leave the list.
    symbols = set(listed.symbol[listed.type == SETTINGS.ordinary_type]) | set(picks.symbol)
    for state in plans.values():
        symbols |= set(state.positions)
    start = today - timedelta(days=SETTINGS.download_days)
    bars, failed = download(client, sorted(symbols), start)
    if failed:
        problems.append(f"not downloaded: {', '.join(failed)}")

    bars = bars[bars.date <= pd.Timestamp(today)]
    quality = check_bars(bars, store.last_stock_count())
    problems += quality.warnings
    if not quality.ok:
        raise BadData("; ".join(quality.errors))
    newest = trading_days(bars)[-1]
    bars = bars[bars.date <= newest].reset_index(drop=True)
    count = bars.symbol.nunique()

    last = store.last_published(version)
    if last is not None and newest.date() <= last:
        _follow(store, picks, bars, problems)
        return ("already_done" if newest.date() == today else "no_new_day"), count
    if np.busday_count(newest.date(), today) > 1:
        raise BadData(f"the newest prices are from {newest.date()}")

    store.save_securities(listed)
    store.save_prices(bars)
    market = Market(bars, store.securities())
    moved = {}
    for name, state in plans.items():
        if state.last_date is not None and state.last_date not in market.days:
            raise BadData(f"the {name} plan was last updated on {state.last_date.date()}, "
                          "which is not in the downloaded prices")  # fmt: skip
        after, trades, _ = continue_plan(state, market, PLANS[name], newest)
        moved[name] = (after, trades)
    lists = {h: market.ranked(newest, h) for h in HORIZON_DAYS}
    store.publish(version, Day(newest.date(), lists, market.signal(newest), moved))
    _follow(store, store.open_picks(), bars, problems)
    return "published", count


def _follow(store: Store, picks: pd.DataFrame, bars: pd.DataFrame, problems: list[str]) -> None:
    """Updates the result of every pick that is still open, and of the average share."""
    days = trading_days(bars)
    rows = []
    for (run, as_of, horizon), group in picks.groupby(["run_id", "as_of", "horizon"]):
        day = pd.Timestamp(as_of)
        if day not in days:
            problems.append(f"list of {as_of} is not in the downloaded prices")
            continue
        everyone = sorted(set(store.run_symbols(int(run))) | set(group.symbol))
        trades = {t.symbol: t for t in simulate(bars, everyone, day, HORIZON_DAYS[horizon])}
        # As in the past-data test, a share that could not be bought earns nothing.
        known = [t.net_return or 0.0 for t in trades.values()]
        average = float(np.mean(known)) if day < days[-1] else None
        for symbol in group.symbol:
            t = trades[symbol]
            rows.append(
                (int(run), symbol, t.status, _date(t.entry_date), t.entry_price,
                 _date(t.exit_date), t.exit_price, t.net_return, average)
            )  # fmt: skip
    if rows:
        store.save_results(pd.DataFrame(rows, columns=RESULT_COLUMNS))


def _date(day: pd.Timestamp | None) -> date | None:
    return day.date() if day is not None else None
