import numpy as np
import pandas as pd
import pytest
from helpers import bars_from

from stockexpert.market import average_index, level_for, market_signal
from stockexpert.quality import trading_days
from stockexpert.sample import make_bars, make_securities


def market(*paths):
    return pd.concat([bars_from(p, f"S{i}") for i, p in enumerate(paths)], ignore_index=True)


def test_average_index_is_the_mean_move():
    index = average_index(market([100.0, 110.0], [100.0, 90.0], [100.0, 106.0]))
    assert index.tolist() == pytest.approx([100, 102])


@pytest.mark.parametrize(
    ("good", "level"),
    [(0, "wait"), (1, "wait"), (2, "slow"), (3, "slow"), (4, "invest"), (5, "invest")],
)
def test_level_for_every_count(good, level):
    assert level_for(good) == level


def test_rising_market():
    up = np.linspace(100, 200, 300)
    s = market_signal(market(up, up, up), pd.bdate_range("2020-01-01", periods=300)[-1])
    assert (s.level, s.good) == ("invest", 5)
    assert len(s.checks) == 5


def test_falling_market():
    noise = np.r_[np.zeros(280), np.tile([6.0, -6.0], 10)]
    down = np.linspace(200, 100, 300) + noise
    s = market_signal(market(down, down, down), pd.bdate_range("2020-01-01", periods=300)[-1])
    assert (s.level, s.good) == ("wait", 0)


def test_too_little_history():
    bars = make_bars(n_days=199)
    assert market_signal(bars, bars.date.max()) is None


def test_future_prices_never_change_the_signal():
    bars = make_bars()
    day = trading_days(bars)[400]
    assert market_signal(bars, day) == market_signal(bars[bars.date <= day], day)


def test_impossible_move_does_not_change_the_average_for_good():
    bars = make_bars(n_symbols=20, n_days=300)
    bad = bars.copy()
    row = bad[(bad.symbol == "S003") & (bad.date == trading_days(bars)[150])].index
    bad.loc[row, "adjusted_close"] *= 100
    assert average_index(bad).iloc[-1] == pytest.approx(average_index(bars).iloc[-1], rel=0.01)


def test_signal_leaves_out_shares_that_hardly_trade():
    up, down = np.linspace(100, 200, 300), np.linspace(200, 100, 300)
    bars = market(up, down, down).assign(volume=1_000_000)
    bars["symbol"] = bars.symbol.map({"S0": "S000", "S1": "S001", "S2": "S002"})
    bars.loc[bars.symbol != "S000", "volume"] = 10
    s = market_signal(bars, bars.date.max(), make_securities(3))
    assert s.level == "invest"
