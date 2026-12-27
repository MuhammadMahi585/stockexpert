"""Raw signals. Higher is always better, and nothing after `as_of` is used."""

import pandas as pd

from stockexpert.config import SETTINGS, Horizon
from stockexpert.quality import trading_days

WINDOW = 253  # one year of daily moves needs one extra price


def compute_signals(
    bars: pd.DataFrame, as_of: pd.Timestamp, symbols: list[str], horizon: Horizon
) -> pd.DataFrame:
    past = bars[bars.date <= as_of]
    days = trading_days(past)[-WINDOW:]
    past = past[past.symbol.isin(symbols) & past.date.isin(days)]
    p = past.pivot(index="date", columns="symbol", values="adjusted_close")
    p = p.reindex(index=days, columns=symbols).ffill()
    year = p.iloc[-252:]

    def ago(n: int) -> pd.Series:
        return p.iloc[-1 - n]

    if horizon == "1m":
        # Counted in today's shares, so a split does not look like more trading.
        shares = past.assign(shares=past.volume * past.close / past.adjusted_close)
        v = shares.pivot(index="date", columns="symbol", values="shares")
        v = v.reindex(index=days, columns=symbols).fillna(0)
        month = p.iloc[-1] / ago(21) - 1
        out = {
            "mom_3m": ago(5) / ago(63) - 1,
            "rel_1m": month - month.mean(),
            "near_high": p.iloc[-1] / year.max(),
            "vol_trend": v.iloc[-20:].mean() / v.iloc[-60:].mean(),
            "low_vol_60": -p.pct_change(fill_method=None).iloc[-60:].std(),
        }
    else:
        out = {
            "mom_12m": ago(21) / ago(251) - 1,
            "above_200d": p.iloc[-1] / p.iloc[-200:].mean() - 1,
            "low_vol_252": -year.pct_change(fill_method=None).std(),
            "small_drawdown": (year / year.cummax() - 1).min(),
        }
    return pd.DataFrame(out)[list(SETTINGS.weights[horizon])].rename_axis("symbol")
