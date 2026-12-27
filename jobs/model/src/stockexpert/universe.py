"""Decides which shares may be ranked."""

import pandas as pd

from stockexpert.config import SETTINGS, Horizon
from stockexpert.quality import trading_days


def eligible(
    bars: pd.DataFrame, securities: pd.DataFrame, as_of: pd.Timestamp, horizon: Horizon
) -> pd.DataFrame:
    """One row for each share: `eligible` and, when it is not, the first `reason`."""
    s = SETTINGS
    past = bars[bars.date <= as_of]
    info = securities.set_index("symbol")
    days = trading_days(past)[-s.liquidity_days :]

    recent = past[past.date.isin(days)]
    value = (recent.close * recent.volume).groupby([recent.date, recent.symbol]).sum()
    value = value.unstack().reindex(index=days, columns=info.index).fillna(0.0)
    history = past.groupby("symbol").size().reindex(info.index, fill_value=0)
    today = info.index.isin(past.loc[past.date == as_of, "symbol"])

    checks = {
        "not an ordinary share": info["type"] != s.ordinary_type,
        "no price today": pd.Series(~today, index=info.index),
        "not enough history": history < s.min_history[horizon],
        "not traded often enough": (value > 0).sum() < s.min_traded_share * s.liquidity_days,
        "too little trading": value.median().fillna(0.0) < s.min_traded_value,
    }
    reason = pd.Series("", index=info.index, name="reason", dtype=object)
    for text, failed in checks.items():
        reason[failed & (reason == "")] = text
    return pd.DataFrame({"eligible": reason == "", "reason": reason})
