import pytest
from pandas.testing import assert_frame_equal

from stockexpert.sample import make_bars


def test_same_seed_same_data():
    assert_frame_equal(make_bars(seed=1), make_bars(seed=1))


def test_different_seed_different_data():
    assert not make_bars(seed=1).equals(make_bars(seed=2))


def test_bars_are_valid():
    b = make_bars()
    assert (b.low <= b[["open", "close"]].min(axis=1)).all()
    assert (b.high >= b[["open", "close"]].max(axis=1)).all()
    assert not b.duplicated(["symbol", "date"]).any()
    assert b.date.dt.day_of_week.max() <= 4


def test_moves_and_trading_stay_realistic():
    b = make_bars()
    moves = b.groupby("symbol").adjusted_close.pct_change().dropna()
    assert moves.abs().max() <= 0.0901
    assert (b.close * b.volume).min() > 10_000_000


def test_drift_creates_a_winner():
    b = make_bars(drift={"S000": 0.004})
    growth = b.groupby("symbol").adjusted_close.agg(lambda x: x.iloc[-1] / x.iloc[0])
    assert growth.idxmax() == "S000"


def test_unknown_drift_symbol_is_rejected():
    with pytest.raises(ValueError, match="S999"):
        make_bars(n_symbols=5, drift={"S999": 0.1})
