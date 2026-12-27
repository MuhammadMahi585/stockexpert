import numpy as np
import pandas as pd
import pytest
from helpers import bars_from

from stockexpert.dividends import rank_dividends, restate
from stockexpert.quality import trading_days
from stockexpert.sample import make_securities

DAYS = 300


def market(**closes):
    return pd.concat(
        [bars_from(c, s, volume=1_000_000) for s, c in closes.items()], ignore_index=True
    )


def paid(symbol, bars, *amounts):
    """Payments spread over the last year."""
    end = bars.date.max()
    dates = [end - pd.Timedelta(days=60 * (i + 1)) for i in range(len(amounts))]
    return pd.DataFrame({"symbol": symbol, "date": dates, "amount": amounts})


FLAT = np.full(DAYS, 100.0)


@pytest.fixture
def bars():
    return market(S000=FLAT, S001=FLAT, S002=FLAT)


def rank(bars, *dividends):
    return rank_dividends(
        bars, pd.concat(dividends), make_securities(3), bars.date.max()
    ).set_index("symbol")


def test_restate_counts_old_payments_in_todays_shares():
    dividends = [
        {"date": "2026-03-10", "value": 3, "unadjustedValue": 15},
        {"date": "2026-12-20", "value": 2, "unadjustedValue": 2},
        {"date": "2026-12-14", "value": 1, "unadjustedValue": None},
    ]
    out = restate("NATF", dividends, [{"date": "2026-12-14", "split": "5.0/1.0"}])
    assert out.amount.tolist() == [3, 1, 2]
    assert out.date.is_monotonic_increasing and set(out.symbol) == {"NATF"}
    assert restate("X", [], []).empty
    assert str(restate("X", [], []).date.dtype) == str(out.date.dtype) == "datetime64[ns]"


def test_yield_and_income(bars):
    r = rank(bars, paid("S000", bars, 2, 3), paid("S001", bars, 4, 4))
    assert r.loc["S000", ["paid", "payments"]].tolist() == [5, 2]
    assert r["yield"].to_dict() == pytest.approx({"S001": 0.08, "S000": 0.05})
    assert r["rank"].to_dict() == {"S001": 1, "S000": 2}


def test_shares_that_pay_nothing_are_left_out(bars):
    assert list(rank(bars, paid("S000", bars, 2, 3)).index) == ["S000"]


def test_one_big_payment_is_not_ranked_but_explained(bars):
    r = rank(bars, paid("S000", bars, 20), paid("S001", bars, 2, 2))
    assert pd.isna(r["rank"]["S000"]) and r["rank"]["S001"] == 1
    assert r.caution["S000"] == "Paid only once in 12 months, so it may not happen again"


def test_payments_older_than_a_year_or_in_the_future_do_not_count(bars):
    old = paid("S000", bars, 2, 2)
    extra = pd.DataFrame(
        {
            "symbol": "S000",
            "date": [bars.date.max() - pd.Timedelta(days=370), bars.date.max() + pd.Timedelta(1)],
            "amount": 50.0,
        }
    )
    assert rank(bars, old, extra).paid["S000"] == 4


def test_very_high_yield_gets_no_extra_points(bars):
    r = rank(bars, paid("S000", bars, 10, 10), paid("S001", bars, 7.5, 7.5))
    assert r.score["S000"] == r.score["S001"]
    assert "unusually high" in r.caution["S000"] and r.caution["S001"] == ""


def test_steady_payer_beats_same_yield_paid_less_often(bars):
    r = rank(bars, paid("S000", bars, 4, 4), paid("S001", bars, 2, 2, 2, 2))
    assert r["rank"]["S001"] == 1


def test_falling_price_lowers_the_score_and_is_explained():
    bars = market(S000=np.linspace(200, 100, DAYS), S001=FLAT, S002=FLAT)
    r = rank(bars, paid("S000", bars, 4, 4), paid("S001", bars, 4, 4))
    assert r["rank"]["S001"] == 1
    assert "fell" in r.caution["S000"]


def test_months_and_sold_too_little():
    bars = market(S000=FLAT, S001=FLAT)
    bars.loc[bars.symbol == "S001", "volume"] = 10
    d = paid("S000", bars, 4, 4)
    r = rank(bars, d, paid("S001", bars, 4, 4))
    assert list(r.index) == ["S000"]
    assert r.months["S000"] == sorted(set(d.date.dt.month))


def test_no_look_ahead(bars):
    day = trading_days(bars)[260]
    d = paid("S000", bars[bars.date <= day], 2, 3)
    later = bars.copy()
    later.loc[later.date > day, ["close", "adjusted_close"]] *= 3
    a = rank_dividends(bars, d, make_securities(3), day)
    b = rank_dividends(later, d, make_securities(3), day)
    pd.testing.assert_frame_equal(a, b)


def test_nothing_paid_gives_an_empty_list(bars):
    assert rank(bars, restate("S000", [], [])).empty
