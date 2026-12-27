import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from stockexpert.quality import trading_days
from stockexpert.sample import make_bars, make_securities
from stockexpert.universe import eligible


@pytest.fixture
def bars():
    return make_bars(n_symbols=5, n_days=300)


SECURITIES = make_securities(5)


def result(bars, horizon="1m", securities=SECURITIES):
    return eligible(bars, securities, bars.date.max(), horizon)


def last(bars, n):
    return bars.symbol.eq("S000") & (bars.date > trading_days(bars)[-n - 1])


def test_all_good(bars):
    r = result(bars)
    assert r.eligible.all() and (r.reason == "").all()
    assert r.eligible.dtype == bool


def test_not_ordinary(bars):
    s = SECURITIES.copy()
    s.loc[0, "type"] = "Preferred Stock"
    assert result(bars, securities=s).reason["S000"] == "not an ordinary share"


@pytest.mark.parametrize(("value", "reason"), [(9_999_999, "too little trading"), (10_000_000, "")])
def test_traded_value(bars, value, reason):
    bars.loc[bars.symbol.eq("S000"), "close"] = 1.0
    bars.loc[bars.symbol.eq("S000"), "volume"] = value
    assert result(bars).reason["S000"] == reason


@pytest.mark.parametrize(("days", "reason"), [(4, "not traded often enough"), (3, "")])
def test_days_without_trading(bars, days, reason):
    rows = bars[last(bars, 60)].index[10 : 10 + days]
    bars.loc[rows, "volume"] = 0
    assert result(bars).reason["S000"] == reason


def test_missing_rows_count_as_no_trading(bars):
    rows = bars[last(bars, 60)].index[10:14]
    assert result(bars.drop(rows)).reason["S000"] == "not traded often enough"


def test_suspended(bars):
    rows = last(bars, 60)
    bars.loc[rows, ["open", "high", "low", "close", "adjusted_close"]] = 50.0
    bars.loc[rows, "volume"] = 0
    assert not result(bars).eligible["S000"]


def test_renamed_stock(bars):
    assert result(bars[bars.symbol.ne("S000") | last(bars, 40)]).reason["S000"] == (
        "not enough history"
    )


def test_history_by_horizon(bars):
    part = bars[bars.symbol.ne("S000") | last(bars, 200)]
    assert result(part, "1m").eligible["S000"]
    assert result(part, "12m").reason["S000"] == "not enough history"


def test_no_price_today(bars):
    assert result(bars[~last(bars, 1)]).reason["S000"] == "no price today"


def test_stock_without_any_prices(bars):
    assert result(bars[bars.symbol.ne("S000")]).reason["S000"] == "no price today"


def test_future_rows_ignored(bars):
    day = trading_days(bars)[250]
    a = eligible(bars, SECURITIES, day, "1m")
    assert_frame_equal(a, eligible(bars[bars.date <= day], SECURITIES, day, "1m"))


def test_no_prices(bars):
    r = eligible(bars.iloc[:0], SECURITIES, pd.Timestamp("2026-01-01"), "1m")
    assert not r.eligible.any()
