"""Ranks shares for income: what they paid in the last 12 months, how steadily, and the price.

This rule has not been tested on past data. Past payments do not promise future ones.
"""

import pandas as pd

from stockexpert.quality import trading_days
from stockexpert.universe import eligible

WEIGHTS = {"yield": 0.45, "steady": 0.25, "trend": 0.30}
MOST_YIELD = 0.15  # a higher yield earns no more points; it is often a one-time payment
MOST_PAYMENTS = 4  # PSX companies usually pay up to four times a year
MIN_PAYMENTS = 2
WORST_TREND = -0.20  # this far below the 200-day average earns no points
BIG_FALL = -0.20
HALF_YEAR = 125  # trading days
COLUMNS = [
    "symbol", "rank", "score", "yield", "paid", "payments", "months", "trend", "caution"
]  # fmt: skip


def restate(symbol: str, dividends: list[dict], splits: list[dict]) -> pd.DataFrame:
    """The provider's payments as rupees for each of today's shares."""
    changes = [(s["date"], *(float(x) for x in s["split"].split("/"))) for s in splits]
    rows = []
    for d in dividends:
        amount = float(d["unadjustedValue"] or d["value"])
        for day, new, old in changes:
            if d["date"] < day:
                amount *= old / new
        rows.append((symbol, pd.Timestamp(d["date"]), amount))
    out = pd.DataFrame(rows, columns=["symbol", "date", "amount"])
    out["date"] = out.date.astype("datetime64[ns]")  # also when there are no payments
    return out.astype({"amount": "float64"}).sort_values("date", ignore_index=True)


def rank_dividends(
    bars: pd.DataFrame, dividends: pd.DataFrame, securities: pd.DataFrame, as_of: pd.Timestamp
) -> pd.DataFrame:
    """Shares that paid in the 12 months to `as_of`, best first.

    Shares that paid only once have no rank and come last, with the reason in `caution`.
    """
    past = bars[bars.date <= as_of]
    ok = eligible(past, securities, as_of, "1m").eligible
    year = dividends[
        (dividends.date <= as_of)
        & (dividends.date > as_of - pd.DateOffset(years=1))
        & dividends.symbol.isin(ok.index[ok])
    ]
    if year.empty:
        return pd.DataFrame(columns=COLUMNS)
    paid = year.groupby("symbol")
    out = pd.DataFrame(
        {
            "paid": paid.amount.sum(),
            "payments": paid.size(),
            "months": paid.date.agg(lambda d: sorted(set(d.dt.month))),
        }
    )
    prices = past[past.symbol.isin(out.index)]
    prices = prices.pivot(index="date", columns="symbol", values="adjusted_close")
    prices = prices.reindex(trading_days(past)).ffill()
    close = past[past.date == as_of].set_index("symbol").close
    out["yield"] = out.paid / close.reindex(out.index)
    out["trend"] = prices.iloc[-1] / prices.iloc[-200:].mean() - 1
    fall = prices.iloc[-1] / prices.iloc[-min(HALF_YEAR, len(prices))] - 1

    points = {
        "yield": out["yield"].clip(upper=MOST_YIELD) / MOST_YIELD,
        "steady": out.payments.clip(upper=MOST_PAYMENTS) / MOST_PAYMENTS,
        "trend": 1 - out.trend.clip(lower=WORST_TREND, upper=0) / WORST_TREND,
    }
    out["score"] = (100 * sum(WEIGHTS[k] * p for k, p in points.items())).round(1)
    out["caution"] = [
        _caution(row["yield"], row["payments"], fall[symbol]) for symbol, row in out.iterrows()
    ]
    once = out.payments < MIN_PAYMENTS
    out = out.reset_index().assign(once=once.to_numpy())
    out = out.sort_values(["once", "score", "symbol"], ascending=[True, False, True])
    out["rank"] = pd.Series(range(1, len(out) + 1), index=out.index).where(~out.once)
    return out[COLUMNS].reset_index(drop=True)


def _caution(yield_: float, payments: int, fall: float) -> str:
    if payments < MIN_PAYMENTS:
        return "Paid only once in 12 months, so it may not happen again"
    if yield_ > MOST_YIELD:
        return "The yield is unusually high. Check why before you trust it"
    if fall < BIG_FALL:
        return f"The price fell {-fall:.0%} in 6 months, more than a year of dividends may repay"
    return ""
