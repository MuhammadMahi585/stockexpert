"""Data checks and the trading calendar."""

from dataclasses import dataclass, field

import pandas as pd

LARGE_MOVE = 0.15
MISSING_DAYS = 0.02
COUNT_DROP = 0.10
BAD_ROWS = 0.01
FULL_DAY = 0.8
PRICES = ["open", "high", "low", "close", "adjusted_close"]


@dataclass
class Quality:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def trading_days(bars: pd.DataFrame) -> pd.DatetimeIndex:
    """Days on which more than half of the shares listed at that time have a price."""
    if bars.empty:
        return pd.DatetimeIndex([], dtype="datetime64[ns]")
    count = bars.groupby("date").symbol.nunique()
    span = bars.groupby("symbol").date.agg(["min", "max"])
    first = span["min"].sort_values().to_numpy()
    last = span["max"].sort_values().to_numpy()
    days = count.index.to_numpy()
    listed = first.searchsorted(days, side="right") - last.searchsorted(days, side="left")
    return pd.DatetimeIndex(count.index[count.to_numpy() > listed / 2])


def drop_unfinished(bars: pd.DataFrame) -> tuple[pd.DataFrame, list[pd.Timestamp]]:
    """Leaves out the newest days while far fewer shares than usual have a price."""
    count = bars.groupby("date").size()
    dropped = []
    while len(count) > 1 and count.iloc[-1] < FULL_DAY * count.iloc[-21:-1].median():
        dropped.append(count.index[-1])
        count = count.iloc[:-1]
    return bars[~bars.date.isin(dropped)], dropped


def clean(bars: pd.DataFrame) -> tuple[pd.DataFrame, Quality]:
    """Repairs days without trading and leaves out broken rows."""
    q = Quality()
    bars = bars.copy()
    # Without trades there is no open, high or low, so the close stands in for them.
    known = (bars.close > 0) & (bars.adjusted_close > 0)
    ranges = ["open", "high", "low"]
    broken = ~(bars[ranges] > 0).all(axis=1) | (bars.high < bars.low)
    quiet = known & broken & (bars.volume == 0)
    for column in ranges:
        bars.loc[quiet, column] = bars.close[quiet]
    bad = (
        ~known
        | (broken & ~quiet)
        | (bars.volume < 0)
        | bars.duplicated(["symbol", "date"], keep="last")
    )
    if bad.any():
        text = f"{int(bad.sum())} broken rows left out: {_names(bars[bad].symbol.unique())}"
        (q.errors if bad.mean() > BAD_ROWS else q.warnings).append(text)
    return bars[~bad].reset_index(drop=True), q


def _names(symbols: pd.Index) -> str:
    more = f" and {len(symbols) - 20} more" if len(symbols) > 20 else ""
    return ", ".join(symbols[:20]) + more


def check_bars(bars: pd.DataFrame, previous_count: int | None) -> Quality:
    q = Quality()
    if bars.empty:
        q.errors.append("no prices were downloaded")
        return q
    if n := int(bars.duplicated(["symbol", "date"]).sum()):
        q.errors.append(f"{n} repeated rows")
    bad = ~(bars[PRICES] > 0).all(axis=1) | (bars.volume < 0)
    if bad.any():
        q.errors.append(f"zero, negative or missing values: {_names(bars[bad].symbol.unique())}")
    upside_down = bars.high < bars.low
    if upside_down.any():
        q.errors.append(f"high below low: {_names(bars[upside_down].symbol.unique())}")
    count = bars.symbol.nunique()
    if previous_count and count < previous_count * (1 - COUNT_DROP):
        q.errors.append(f"only {count} shares have prices; last time it was {previous_count}")
    if q.errors:
        return q

    ordered = bars.sort_values(["symbol", "date"])
    moves = ordered.groupby("symbol").adjusted_close.pct_change().abs()
    large = ordered[moves > LARGE_MOVE].symbol.unique()
    if len(large):
        q.warnings.append(f"moves above 15%: {_names(large)}")
    days = trading_days(bars)
    span = bars[bars.date.isin(days)].groupby("symbol").date.agg(["min", "max", "count"])
    expected = days.searchsorted(span["max"], side="right") - days.searchsorted(span["min"])
    gaps = span.index[span["count"] < expected * (1 - MISSING_DAYS)]
    if len(gaps):
        q.warnings.append(f"more than 2% of days missing: {_names(gaps)}")
    return q
