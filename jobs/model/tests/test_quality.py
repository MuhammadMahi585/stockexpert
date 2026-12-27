import pandas as pd
import pytest

from stockexpert.quality import check_bars, clean, drop_unfinished, trading_days
from stockexpert.sample import make_bars


@pytest.fixture
def bars():
    return make_bars()


def test_clean(bars):
    q = check_bars(bars, 30)
    assert q.ok and q.errors == [] and q.warnings == []


def test_duplicate(bars):
    assert not check_bars(pd.concat([bars, bars.iloc[[5]]]), None).ok


@pytest.mark.parametrize("column", ["open", "high", "low", "close", "adjusted_close"])
@pytest.mark.parametrize("value", [0, -1, float("nan")])
def test_bad_price(bars, column, value):
    bars.loc[100, column] = value
    assert not check_bars(bars, None).ok


def test_negative_volume(bars):
    bars.loc[100, "volume"] = -1
    assert not check_bars(bars, None).ok


def test_high_below_low(bars):
    low, high = bars.low[100], bars.high[100]
    bars.loc[100, "high"], bars.loc[100, "low"] = low, high
    assert low < high
    assert not check_bars(bars, None).ok


def test_stock_count_drop(bars):
    assert not check_bars(bars, 40).ok
    assert check_bars(bars, 33).ok


def test_no_prices_at_all(bars):
    assert not check_bars(bars.iloc[:0], None).ok


def test_large_move(bars):
    bars.loc[bars.symbol.eq("S003") & (bars.date >= bars.date[300]), "adjusted_close"] *= 1.3
    q = check_bars(bars, None)
    assert q.ok and len(q.warnings) == 1 and "S003" in q.warnings[0]


def test_missing_days(bars):
    drop = bars[bars.symbol.eq("S004")].index[100:130]
    q = check_bars(bars.drop(drop), None)
    assert q.ok and len(q.warnings) == 1 and "S004" in q.warnings[0]


def test_trading_day_needs_more_than_half(bars):
    day = bars.date[300]
    keep = bars.date.ne(day) | bars.symbol.isin(["S000", "S001"])
    assert day not in trading_days(bars[keep])
    assert len(trading_days(bars[keep])) == 599


def test_removed_companies_do_not_hide_later_days(bars):
    """20 of 30 companies leave the market; the other 10 still define trading days."""
    gone = bars.symbol.isin([f"S{i:03d}" for i in range(20)]) & (bars.date > bars.date[200])
    assert len(trading_days(bars[~gone])) == 600


def test_no_trading_days_without_prices(bars):
    assert len(trading_days(bars.iloc[:0])) == 0


# ---- repairing the provider's rows
@pytest.mark.parametrize("empty", [0, float("nan")])
def test_day_without_trading_gets_the_close_as_its_prices(bars, empty):
    bars.loc[100, ["open", "high", "low", "volume"]] = [empty, empty, empty, 0]
    fixed, q = clean(bars)
    assert q.ok and q.warnings == [] and len(fixed) == len(bars)
    assert (fixed.loc[100, ["open", "high", "low"]] == bars.close[100]).all()
    assert check_bars(fixed, None).ok


def test_one_bad_row_is_left_out_with_a_warning(bars):
    bars.loc[100, "close"] = 0
    bars = pd.concat([bars, bars.iloc[[5]]])
    fixed, q = clean(bars)
    assert q.ok and "S000" in q.warnings[0]
    assert len(fixed) == 600 * 30 - 1
    assert check_bars(fixed, None).ok


def test_many_bad_rows_are_an_error(bars):
    bars.loc[bars.index[::50], "close"] = 0
    assert not clean(bars)[1].ok


def test_unfinished_last_day_is_not_used(bars):
    last = bars.date.max()
    few = bars[(bars.date < last) | bars.symbol.isin(["S000", "S001", "S002"])]
    fixed, dropped = drop_unfinished(few)
    assert dropped == [last]
    assert fixed.date.max() == trading_days(bars)[-2]
    assert drop_unfinished(bars)[1] == []
    assert drop_unfinished(bars[(bars.date < last) | bars.symbol.ne("S000")])[1] == []
