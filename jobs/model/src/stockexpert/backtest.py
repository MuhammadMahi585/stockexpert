"""Tests the ranking on past data and decides its status."""

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from stockexpert.config import HORIZON_DAYS, SETTINGS, Horizon
from stockexpert.quality import trading_days
from stockexpert.ranking import rank_stocks, top_picks
from stockexpert.signals import compute_signals
from stockexpert.trading import simulate

Status = Literal["PASSED", "NOT_YET_PROVEN", "FAILED", "LIMITED_EVIDENCE"]
EXAM_DAYS = 252
TRIALS = 100
MIN_YEARS = 5


@dataclass
class Result:
    horizon: Horizon
    periods: pd.DataFrame
    by_year: pd.DataFrame
    total_return: float
    average_stock_return: float
    momentum_return: float
    random_wins: int
    double_cost_excess: float
    ended_early: int


def _total(returns) -> float:
    return float(np.prod(1 + np.asarray(returns, dtype=float)) - 1)


def _list_days(days: pd.DatetimeIndex, horizon: Horizon, final_exam: bool) -> pd.DatetimeIndex:
    hold = HORIZON_DAYS[horizon]
    exam = len(days) - EXAM_DAYS
    # The exam's first list uses only prices from before the exam.
    first, last = (
        (exam - 1, len(days) - 1) if final_exam else (SETTINGS.min_history[horizon] - 1, exam - 1)
    )
    return days[[i for i in range(max(first, 0), len(days), hold) if i + hold <= last]]


def run_backtest(
    bars: pd.DataFrame,
    securities: pd.DataFrame,
    horizon: Horizon,
    final_exam: bool = False,
    seed: int = 7,
    cost: float = SETTINGS.cost_per_side,
) -> Result:
    rng = np.random.default_rng(seed)
    rows, trials, ended = [], [], 0
    # What a result becomes if costs double.
    double = (1 - 2 * cost) / (1 + 2 * cost) * (1 + cost) / (1 - cost)
    for as_of in _list_days(trading_days(bars), horizon, final_exam):
        ranked = rank_stocks(bars, securities, as_of, horizon)
        if ranked.empty:
            continue
        symbols = ranked.symbol.tolist()
        trades = {t.symbol: t for t in simulate(bars, symbols, as_of, HORIZON_DAYS[horizon], cost)}
        # A share that could not be bought earns nothing, as unused cash.
        net = pd.Series({s: trades[s].net_return or 0.0 for s in symbols})
        bought = pd.Series({s: trades[s].status != "not_bought" for s in symbols})
        twice = net.where(~bought, (1 + net) * double - 1)
        picks = top_picks(ranked).symbol.tolist()
        past = bars[(bars.date <= as_of) & (bars.date > as_of - pd.Timedelta(days=430))]
        trend = compute_signals(past, as_of, sorted(symbols), "1m")["mom_3m"]
        momentum = trend.sort_values(ascending=False, kind="stable").index[: len(picks)]
        rows.append(
            {
                "as_of": as_of,
                "year": as_of.year,
                "strategy": net[picks].mean(),
                "average_stock": net.mean(),
                "momentum": net[momentum].mean(),
                "strategy_double": twice[picks].mean(),
                "average_double": twice.mean(),
            }
        )
        order = rng.random((TRIALS, len(symbols))).argsort(axis=1)[:, : len(picks)]
        trials.append(net.to_numpy()[order].mean(axis=1))
        ended += sum(trades[s].status == "ended_early" for s in picks)

    columns = ["as_of", "year", "strategy", "average_stock", "momentum"]
    p = pd.DataFrame(rows, columns=[*columns, "strategy_double", "average_double"])
    by_year = p.groupby("year")[columns[2:]].agg(_total).reset_index()
    total = _total(p.strategy)
    random_totals = np.prod(1 + np.array(trials), axis=0) - 1 if trials else np.array([])
    return Result(
        horizon=horizon,
        periods=p[columns],
        by_year=by_year,
        total_return=total,
        average_stock_return=_total(p.average_stock),
        momentum_return=_total(p.momentum),
        random_wins=int((total > random_totals).sum()),
        double_cost_excess=_total(p.strategy_double) - _total(p.average_double),
        ended_early=ended,
    )


def decide_status(
    horizon: Horizon, main: Result, exam: Result | None, plan_beats_average: bool | None = None
) -> Status:
    """The five rules in the design, plus one: the plan built on the list must also win."""

    def beats(r: Result) -> bool:
        return r.total_return > r.average_stock_return

    tested = not main.periods.empty
    if tested and not beats(main):
        return "FAILED"
    if horizon == "12m":
        return "LIMITED_EVIDENCE"
    if exam is not None and not exam.periods.empty and not beats(exam):
        return "FAILED"
    good_years = (main.by_year.strategy > main.by_year.average_stock).mean()
    passed = (
        tested
        and exam is not None
        and not exam.periods.empty
        and len(main.by_year) >= MIN_YEARS
        and good_years >= 0.6
        and main.random_wins >= 95
        and main.double_cost_excess > 0
        and plan_beats_average is True
    )
    return "PASSED" if passed else "NOT_YET_PROVEN"
