"""Scores, risk, reasons and the top list."""

import numpy as np
import pandas as pd

from stockexpert.config import SETTINGS, Horizon
from stockexpert.quality import trading_days
from stockexpert.signals import compute_signals
from stockexpert.trading import LOCKS, locked_days
from stockexpert.universe import eligible

COLUMNS = ["symbol", "rank", "score", "risk", "reasons", "caution", "signals"]
REASONS = {
    "mom_3m": "Strong 3-month trend",
    "rel_1m": "Stronger than the average stock this month",
    "near_high": "Close to its 52-week high",
    "vol_trend": "Trading volume is rising",
    "low_vol_60": "Steady recent price",
    "mom_12m": "Strong 12-month trend",
    "above_200d": "Above its 200-day average",
    "low_vol_252": "Steady price over the year",
    "small_drawdown": "Small falls over the year",
}
CAUTIONS = {
    "mom_3m": "Its 3-month trend is weaker than its other signals",
    "rel_1m": "It was not strong this month",
    "near_high": "It is below its 52-week high",
    "vol_trend": "Its trading volume is not rising",
    "low_vol_60": "Its price has moved a lot recently",
    "mom_12m": "Its 12-month trend is weaker than its other signals",
    "above_200d": "It is not far above its 200-day average",
    "low_vol_252": "Its price moved a lot this year",
    "small_drawdown": "It had a large fall this year",
}


def daily_moves(bars: pd.DataFrame, as_of: pd.Timestamp, symbols: list[str]) -> pd.Series:
    """Standard deviation of daily returns over 60 trading days."""
    return -compute_signals(bars, as_of, symbols, "1m")["low_vol_60"]


def _risk(bars: pd.DataFrame, as_of: pd.Timestamp, symbols: list[str]) -> pd.Series:
    place = daily_moves(bars, as_of, symbols).rank(method="first", pct=True)
    risk = pd.Series(
        np.select([place <= 1 / 3 + 1e-9, place <= 2 / 3 + 1e-9], ["Low", "Medium"], "High"),
        index=place.index,
    )
    days = trading_days(bars[bars.date <= as_of])[-6:]
    recent = bars[bars.symbol.isin(symbols) & bars.date.isin(days)]
    locked = locked_days(recent)
    risk[locked.loc[locked[LOCKS].any(axis=1), "symbol"].unique()] = "High"
    return risk


def rank_stocks(
    bars: pd.DataFrame, securities: pd.DataFrame, as_of: pd.Timestamp, horizon: Horizon
) -> pd.DataFrame:
    # Every signal needs about one year, so older rows are left out for speed.
    past = bars[(bars.date <= as_of) & (bars.date > as_of - pd.Timedelta(days=430))]
    ok = eligible(past, securities, as_of, horizon)
    symbols = sorted(ok.index[ok.eligible])
    if not symbols:
        return pd.DataFrame(columns=COLUMNS)

    raw = compute_signals(past, as_of, symbols, horizon)
    place = raw.rank(pct=True, na_option="top")
    weights = pd.Series(SETTINGS.weights[horizon])
    parts = place * weights
    total = parts.sum(axis=1).round(9)
    below = total.rank(method="min") - 1

    out = pd.DataFrame(
        {
            "symbol": symbols,
            "score": (100 * below / len(symbols)).round(1).to_numpy(),
            "risk": _risk(past, as_of, symbols)[symbols].to_numpy(),
            "reasons": [
                [REASONS[n] for n in row.sort_values(ascending=False, kind="stable").index[:2]]
                for _, row in parts.iterrows()
            ],
            "caution": [CAUTIONS[row.idxmin()] for _, row in place.iterrows()],
            "signals": [(row * 100).round(1).to_dict() for _, row in place.iterrows()],
            "total": total.to_numpy(),
        }
    )
    out = out.sort_values(["total", "symbol"], ascending=[False, True], ignore_index=True)
    out["rank"] = range(1, len(out) + 1)
    return out[COLUMNS]


def top_picks(ranked: pd.DataFrame) -> pd.DataFrame:
    return ranked.head(SETTINGS.top_n)
