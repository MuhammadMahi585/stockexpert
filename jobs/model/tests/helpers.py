import pandas as pd


def bars_from(closes, symbol="A", opens=None, lows=None, volume=1_000_000, start="2020-01-01"):
    """Simple bars from a list of closes. The open defaults to the previous close."""
    closes = pd.Series(closes, dtype="float64")
    opens = closes.shift().fillna(closes) if opens is None else pd.Series(opens, dtype="float64")
    top = pd.concat([opens, closes], axis=1).max(axis=1)
    low = pd.concat([opens, closes], axis=1).min(axis=1) if lows is None else pd.Series(lows)
    return pd.DataFrame(
        {
            "symbol": symbol,
            "date": pd.bdate_range(start, periods=len(closes)).as_unit("ns"),
            "open": opens,
            "high": top,
            "low": low.astype("float64"),
            "close": closes,
            "adjusted_close": closes,
            "volume": volume,
        }
    )
