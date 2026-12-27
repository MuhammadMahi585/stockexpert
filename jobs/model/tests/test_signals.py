import numpy as np
import pandas as pd
import pytest
from helpers import bars_from
from pandas.testing import assert_frame_equal

from stockexpert.quality import trading_days
from stockexpert.ranking import rank_stocks
from stockexpert.sample import make_bars, make_securities
from stockexpert.signals import compute_signals


@pytest.fixture(scope="module")
def two():
    """A climbs by 1 a day from 100; B stays at 50."""
    a = bars_from(np.arange(100.0, 400.0), "A")
    a["volume"] = np.r_[np.full(280, 1000), np.full(20, 4000)]
    return pd.concat([a, bars_from([50.0] * 300, "B")], ignore_index=True)


def signal(bars, horizon, name):
    return compute_signals(bars, bars.date.max(), ["A", "B"], horizon)[name]


# The last price of A is 399, so P[-n] is 399 - n.
EXPECTED = [
    ("1m", "mom_3m", 394 / 336 - 1),
    ("1m", "rel_1m", (399 / 378 - 1) / 2),
    ("1m", "near_high", 1.0),
    ("1m", "vol_trend", 4000 / 2000),
    ("12m", "mom_12m", 378 / 148 - 1),
    ("12m", "above_200d", 399 / 299.5 - 1),
    ("12m", "small_drawdown", 0.0),
]


@pytest.mark.parametrize(("horizon", "name", "value"), EXPECTED)
def test_value_by_hand(two, horizon, name, value):
    assert signal(two, horizon, name)["A"] == pytest.approx(value)


def test_steady_price_beats_a_moving_one():
    moving = bars_from([100.0, 102.0] * 150, "A")
    bars = pd.concat([moving, bars_from([50.0] * 300, "B")], ignore_index=True)
    for horizon, name, days in (("1m", "low_vol_60", 60), ("12m", "low_vol_252", 251)):
        s = signal(bars, horizon, name)
        moves = np.array([102 / 100 - 1, 100 / 102 - 1] * 200)[:days]
        assert s["B"] == 0
        assert s["A"] == pytest.approx(-moves.std(ddof=1), rel=0.02)


def test_drawdown_by_hand():
    bars = pd.concat(
        [bars_from([100.0] * 200 + [75.0] * 50 + [90.0] * 50, "A"), bars_from([50.0] * 300, "B")]
    )
    assert signal(bars, "12m", "small_drawdown")["A"] == pytest.approx(-0.25)
    assert signal(bars, "1m", "near_high")["A"] == pytest.approx(0.9)


@pytest.mark.parametrize("horizon", ["1m", "12m"])
def test_future_prices_never_change_a_score(horizon):
    bars = make_bars(n_days=600)
    as_of = trading_days(bars)[400]
    changed = bars.copy()
    prices = ["open", "high", "low", "close", "adjusted_close"]
    changed.loc[changed.date > as_of, prices] *= 3
    past = bars[bars.date <= as_of]
    a, b, c = (rank_stocks(x, make_securities(), as_of, horizon) for x in (bars, changed, past))
    assert len(a) == 30
    assert_frame_equal(a, b)
    assert_frame_equal(a, c)


def test_split_does_not_look_like_more_trading():
    bars = make_bars(n_symbols=10, n_days=450)
    day = trading_days(bars)[400]
    split = trading_days(bars)[390]
    own = bars.symbol == "S003"
    after = bars.copy()
    after.loc[own & (bars.date >= split), "volume"] *= 5
    after.loc[own & (bars.date < split), "adjusted_close"] /= 5
    after.loc[own & (bars.date >= split), ["open", "high", "low", "close", "adjusted_close"]] /= 5
    before = compute_signals(bars, day, ["S001", "S003"], "1m")
    assert compute_signals(after, day, ["S001", "S003"], "1m").vol_trend["S003"] == pytest.approx(
        before.vol_trend["S003"], rel=1e-3
    )
