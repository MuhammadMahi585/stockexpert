"""A made-up market for tests. It contains no real prices."""

import numpy as np
import pandas as pd

COLUMNS = ["symbol", "date", "open", "high", "low", "close", "adjusted_close", "volume"]


def make_bars(
    n_symbols: int = 30,
    n_days: int = 600,
    seed: int = 7,
    drift: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Random daily prices. `drift` adds an extra daily return to chosen symbols."""
    rng = np.random.default_rng(seed)
    symbols = [f"S{i:03d}" for i in range(n_symbols)]
    drift = drift or {}
    if unknown := set(drift) - set(symbols):
        raise ValueError(f"unknown symbols in drift: {sorted(unknown)}")
    dates = pd.bdate_range("2015-01-01", periods=n_days).as_unit("ns")
    extra = np.array([drift.get(s, 0.0) for s in symbols])

    volatility = rng.uniform(0.008, 0.025, n_symbols)
    moves = rng.normal(0, 1, (n_days, n_symbols)) * volatility + extra
    moves = np.clip(moves, -0.09, 0.09)
    close = rng.uniform(20, 400, n_symbols) * np.cumprod(1 + moves, axis=0)
    previous = close / (1 + moves)
    open_ = previous * (1 + np.clip(moves * rng.uniform(0, 1, moves.shape), -0.09, 0.09))
    high = np.maximum(open_, close) * (1 + rng.uniform(0, 0.005, moves.shape))
    low = np.minimum(open_, close) * (1 - rng.uniform(0, 0.005, moves.shape))
    traded_value = rng.uniform(20e6, 200e6, moves.shape)

    bars = pd.DataFrame(
        {
            "symbol": np.repeat(symbols, n_days),
            "date": np.tile(dates, n_symbols),
            "open": open_.T.ravel(),
            "high": high.T.ravel(),
            "low": low.T.ravel(),
            "close": close.T.ravel(),
            "adjusted_close": close.T.ravel(),
            "volume": np.ceil(traded_value / close).T.ravel().astype("int64"),
        }
    )
    return bars[COLUMNS]


def make_securities(n_symbols: int = 30) -> pd.DataFrame:
    """Made-up company list that matches `make_bars`, with five sectors."""
    return pd.DataFrame(
        {
            "symbol": [f"S{i:03d}" for i in range(n_symbols)],
            "name": [f"Sample {i}" for i in range(n_symbols)],
            "type": "Common Stock",
            "active": True,
            "sector": [f"Sector {i % 5}" for i in range(n_symbols)],
        }
    )
