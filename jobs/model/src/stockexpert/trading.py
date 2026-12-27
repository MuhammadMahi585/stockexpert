"""Realistic buying and selling: next-day opening price, costs and price limits."""

from dataclasses import dataclass
from typing import Literal

import pandas as pd

from stockexpert.config import SETTINGS
from stockexpert.quality import trading_days

SILENT_DAYS = 20  # after this many days without a price, the share has stopped trading
LOCKS = ["open_up", "close_up", "open_down", "close_down"]


def locked_days(bars: pd.DataFrame) -> pd.DataFrame:
    """Days on which a share opened or closed at its daily price limit."""
    b = bars.sort_values(["symbol", "date"])
    # The previous close on today's basis, so a split or dividend is not a move.
    ref = b.groupby("symbol").adjusted_close.shift() * b.close / b.adjusted_close
    limit = (ref * SETTINGS.price_limit).clip(lower=SETTINGS.price_limit_min_pkr)
    near = limit - ref * 0.005
    return pd.DataFrame(
        {
            "symbol": b.symbol,
            "date": b.date,
            "open_up": b.open >= ref + near,
            "close_up": b.close >= ref + near,
            "open_down": b.open <= ref - near,
            "close_down": b.close <= ref - near,
        }
    )


@dataclass
class Trade:
    symbol: str
    status: Literal["closed", "open", "not_bought", "ended_early"]
    entry_date: pd.Timestamp | None = None
    entry_price: float | None = None
    exit_date: pd.Timestamp | None = None
    exit_price: float | None = None
    net_return: float | None = None


def net_return(entry: float, exit_: float, cost: float) -> float:
    return exit_ * (1 - cost) / (entry * (1 + cost)) - 1


def simulate(
    bars: pd.DataFrame,
    symbols: list[str],
    as_of: pd.Timestamp,
    days: int,
    cost: float = SETTINGS.cost_per_side,
) -> list[Trade]:
    """Buy at the next opening price and sell at the close `days` trading days after `as_of`."""
    after = trading_days(bars[bars.date >= as_of])
    after = after[after > as_of]
    if after.empty:
        return [Trade(s, "open") for s in symbols]
    own = bars[bars.symbol.isin(symbols) & (bars.date >= as_of - pd.Timedelta(days=20))]
    own = own.merge(locked_days(own), on=["symbol", "date"])
    own = own[own.date > as_of]
    groups = dict(list(own.groupby("symbol")))
    return [_trade(s, groups.get(s), after, days, cost) for s in symbols]


def _trade(
    symbol: str, own: pd.DataFrame | None, after: pd.DatetimeIndex, days: int, cost: float
) -> Trade:
    if own is None or own.date.iloc[0] != after[0]:
        return Trade(symbol, "not_bought")
    first = own.iloc[0]
    if first.open_up or first.volume <= 0:
        return Trade(symbol, "not_bought")
    entry = float(first.open * first.adjusted_close / first.close)
    due = after[days - 1] if len(after) >= days else None
    sale = (
        own[(own.date >= due) & ~own.close_down & (own.volume > 0)] if due is not None else own[:0]
    )
    if len(sale):
        row, status = sale.iloc[0], "closed"
    else:
        row = own.iloc[-1]
        ended = (after > row.date).sum() > SILENT_DAYS
        status = "ended_early" if ended else "open"
    price = float(row.adjusted_close)
    result = net_return(entry, price, cost)
    if status == "open":
        return Trade(symbol, status, first.date, entry, None, None, result)
    return Trade(symbol, status, first.date, entry, row.date, price, result)
