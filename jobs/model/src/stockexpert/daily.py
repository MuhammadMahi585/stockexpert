"""One daily run: download, check, rank, move the plans forward, publish and follow results."""

from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd

from stockexpert.config import HORIZON_DAYS, SETTINGS
from stockexpert.eodhd import DownloadError, EodhdClient
from stockexpert.plan import PLANS, Market, continue_plan
from stockexpert.quality import check_bars, clean, drop_unfinished, trading_days
from stockexpert.store import RESULT_COLUMNS, Day, Store
from stockexpert.trading import simulate

Outcome = Literal["published", "no_new_day", "already_done", "bad_data"]
DOWNLOADS_AT_ONCE = 8
LONGEST_HOLIDAY = 5  # weekdays
MIN_SECTORS = 5  # fewer cannot fill the long plan with two shares each


class BadData(Exception):
    """The data cannot be trusted, so nothing is published."""


def download(
    client: EodhdClient,
    symbols: list[str],
    start: date,
    gone: Collection[str] = (),
    needed: Collection[str] = (),
) -> tuple[pd.DataFrame, list[str]]:
    """Prices of all symbols, and the symbols that failed.

    The provider may have forgotten a share that is `gone`; that is not a failure.
    Every `needed` share must arrive, because a plan holds or trades it.
    """

    def get(symbol: str) -> pd.DataFrame | DownloadError | None:
        try:
            return client.get_bars(symbol, start)
        except DownloadError as error:
            return None if error.status == 404 and symbol in gone else error

    with ThreadPoolExecutor(DOWNLOADS_AT_ONCE) as pool:
        replies = dict(zip(symbols, pool.map(get, symbols), strict=True))
    errors = {s: r for s, r in replies.items() if isinstance(r, DownloadError)}
    if len(errors) > SETTINGS.max_failed_downloads * len(symbols):
        first = next(iter(errors.values()))
        raise BadData(f"{len(errors)} of {len(symbols)} downloads failed: "
                      f"{', '.join(list(errors)[:20])}. The first error: {first}")  # fmt: skip
    if missing := sorted(set(errors) & set(needed)):
        raise BadData(f"a plan needs these shares, but they failed: {', '.join(missing)}")
    good = [r for r in replies.values() if isinstance(r, pd.DataFrame) and len(r)]
    if not good:
        raise BadData("no prices were downloaded")
    return pd.concat(good, ignore_index=True), list(errors)


def run_daily(
    client: EodhdClient, store: Store, today: date, version: str, after_open: bool = False
) -> Outcome:
    """`after_open`: today's market has already opened, so yesterday's list comes too late."""
    job = store.start_job(today)
    problems: list[str] = []
    try:
        outcome, count = _run(client, store, today, version, after_open, problems)
    except (BadData, DownloadError) as error:
        store.finish_job(job, "bad_data", [str(error), *problems])
        return "bad_data"
    except Exception as error:
        # Only the type: a message could hold a database address.
        store.finish_job(job, "error", [type(error).__name__, *problems])
        raise
    store.finish_job(job, outcome, problems, count)
    return outcome


def _run(client, store, today, version, after_open, problems) -> tuple[Outcome, int]:
    plans = {name: store.plan_state(version, name) for name in PLANS}
    bars, listed, failed = _prices(client, store, today, plans, problems)
    newest = trading_days(bars)[-1]
    bars = bars[bars.date <= newest].reset_index(drop=True)
    count = bars.symbol.nunique()
    age = np.busday_count(newest.date(), today)

    last = store.last_published(version)
    if last is not None and newest.date() <= last:
        if age > LONGEST_HOLIDAY:
            raise BadData(f"there have been no new prices since {newest.date()}")
        _follow(store, bars, failed, problems)
        return ("already_done" if newest.date() == today else "no_new_day"), count
    if age > 1:
        raise BadData(f"the newest prices are from {newest.date()}")

    late = after_open and newest.date() < today
    if late:
        problems.append("this list is late: today's market had already opened")
    store.save_securities(listed)
    store.save_prices(bars)
    market = Market(bars, store.securities())
    moved = _move_plans(plans, market, newest, problems)
    lists = {h: market.ranked(newest, h) for h in HORIZON_DAYS}
    day = Day(newest.date(), lists, market.signal(newest), moved, late)
    if not store.publish(version, day):
        return "already_done", count
    _follow(store, bars, failed, problems)
    return "published", count


def _prices(client, store, today, plans, problems) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Checked prices of every share on the list and every share we still follow."""
    listed = client.list_symbols()
    current = set(listed.symbol[listed.type == SETTINGS.ordinary_type])
    picks = store.open_picks()
    ranked = store.run_symbols(sorted(set(picks.run_id)))
    needed = {s for p in plans.values() for s in [*p.positions, *(o.symbol for o in p.orders)]}
    symbols = current | needed | set(picks.symbol) | {s for r in ranked.values() for s in r}

    # Replaying a missed day needs as much history as that day had.
    window = timedelta(days=SETTINGS.download_days)
    starts = [today, *(p.last_date.date() for p in plans.values() if p.last_date is not None)]
    start = min([min(starts) - window, *picks.as_of])
    bars, failed = download(client, sorted(symbols), start, symbols - current, needed)
    if failed:
        problems.append(f"not downloaded: {', '.join(failed)}")

    bars, repaired = clean(bars[bars.date <= pd.Timestamp(today)])
    problems += repaired.warnings
    if not repaired.ok:
        raise BadData("; ".join(repaired.errors))
    bars, unfinished = drop_unfinished(bars)
    for day in unfinished:
        problems.append(f"prices for {day.date()} are not complete yet")
    quality = check_bars(bars, store.last_stock_count())
    problems += quality.warnings
    if not quality.ok:
        raise BadData("; ".join(quality.errors))
    return bars, listed, failed


def _move_plans(plans, market: Market, newest: pd.Timestamp, problems: list[str]) -> dict:
    moved = {}
    for name, state in plans.items():
        rules = PLANS[name]
        if state.last_date is None:
            if rules.per_sector and market.securities.sector.nunique() < MIN_SECTORS:
                problems.append(f"the {name} plan has not started: add the sectors of the shares")
                continue
        elif state.last_date not in market.days:
            raise BadData(f"the {name} plan was last updated on {state.last_date.date()}, "
                          "which is not in the downloaded prices")  # fmt: skip
        after, trades, _ = continue_plan(state, market, rules, newest)
        moved[name] = (after, trades)
    return moved


def _follow(store: Store, bars: pd.DataFrame, failed: list[str], problems: list[str]) -> None:
    """Updates the result of every pick that is still open, and of the average share."""
    picks = store.open_picks()
    ranked = store.run_symbols(sorted(set(picks.run_id)))
    # Nothing is decided about a share without new data.
    known = set(bars.symbol) - set(failed)
    days = trading_days(bars)
    rows = []
    for (run, as_of, horizon), group in picks.groupby(["run_id", "as_of", "horizon"]):
        day = pd.Timestamp(as_of)
        if day not in days:
            problems.append(f"list of {as_of} is not in the downloaded prices")
            continue
        everyone = sorted((set(ranked[run]) | set(group.symbol)) & known)
        trades = {t.symbol: t for t in simulate(bars, everyone, day, HORIZON_DAYS[horizon])}
        # As in the past-data test, a share that could not be bought earns nothing.
        results = [t.net_return or 0.0 for t in trades.values()]
        average = float(np.mean(results)) if results and day < days[-1] else None
        for symbol in group.symbol[group.symbol.isin(known)]:
            t = trades[symbol]
            rows.append(
                (int(run), symbol, t.status, _date(t.entry_date), t.entry_price,
                 _date(t.exit_date), t.exit_price, t.net_return,
                 None if t.status == "not_bought" else average)
            )  # fmt: skip
    if rows:
        store.save_results(pd.DataFrame(rows, columns=RESULT_COLUMNS))


def _date(day: pd.Timestamp | None) -> date | None:
    return day.date() if day is not None else None
