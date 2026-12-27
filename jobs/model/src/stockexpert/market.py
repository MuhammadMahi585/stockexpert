"""One signal for the whole market, from daily prices only."""

from dataclasses import dataclass
from typing import Literal

import pandas as pd

from stockexpert.quality import trading_days
from stockexpert.universe import eligible

Level = Literal["invest", "slow", "wait"]
MIN_HISTORY = 200
IMPOSSIBLE = 0.5  # PSX limits stop a real price from moving this much in a day


@dataclass(frozen=True)
class MarketSignal:
    level: Level
    good: int
    checks: tuple[tuple[str, bool], ...]


def level_for(good: int) -> Level:
    return "invest" if good >= 4 else "slow" if good >= 2 else "wait"


def _prices(bars: pd.DataFrame) -> pd.DataFrame:
    p = bars.pivot(index="date", columns="symbol", values="adjusted_close")
    return p.reindex(trading_days(bars))


def average_index(bars: pd.DataFrame) -> pd.Series:
    """The average share, starting at 100: every share's daily move counts equally."""
    moves = _prices(bars).pct_change(fill_method=None)
    moves = moves.where(moves.abs() <= IMPOSSIBLE).mean(axis=1).fillna(0)
    return 100 * (1 + moves).cumprod()


def market_signal(
    bars: pd.DataFrame, as_of: pd.Timestamp, securities: pd.DataFrame | None = None
) -> MarketSignal | None:
    """None when there is too little history to judge.

    With `securities`, only shares that trade enough to be ranked are counted.
    """
    past = bars[(bars.date <= as_of) & (bars.date > as_of - pd.Timedelta(days=430))]
    if securities is not None:
        ok = eligible(past, securities, as_of, "1m").eligible
        past = past[past.symbol.isin(ok.index[ok])]
    p = _prices(past)
    if len(p) < MIN_HISTORY:
        return None
    index = average_index(past)
    moves = index.pct_change()
    now = p.iloc[-1].dropna()
    p = p[now.index]
    above = (now > p.iloc[-200:].mean()).mean()
    year = p.iloc[-252:]
    highs = (now >= year.max() * 0.98).sum()
    lows = (now <= year.min() * 1.02).sum()
    checks = (
        ("The average share is above its 200-day average", index.iloc[-1] > index[-200:].mean()),
        ("At least half of all shares are above their 200-day averages", above >= 0.5),
        ("The average share rose over the last month", index.iloc[-1] > index.iloc[-22]),
        (
            "Daily price swings are normal",
            moves.iloc[-20:].std() <= moves.iloc[-120:].std() * 1.1,
        ),
        ("More shares are near a yearly high than a yearly low", highs > lows),
    )
    checks = tuple((text, bool(result)) for text, result in checks)
    good = sum(result for _, result in checks)
    return MarketSignal(level_for(good), good, checks)
