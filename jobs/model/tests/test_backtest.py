from dataclasses import replace

import pandas as pd
import pytest

from stockexpert.backtest import Result, decide_status, run_backtest
from stockexpert.quality import trading_days
from stockexpert.sample import make_bars, make_securities


@pytest.fixture(scope="module")
def edge():
    drift = {f"S{i:03d}": 0.006 for i in range(5)}
    bars = make_bars(n_symbols=40, n_days=700, drift=drift)
    return bars, run_backtest(bars, make_securities(40), "1m")


def test_finds_a_real_edge(edge):
    _, r = edge
    assert r.total_return > r.average_stock_return
    assert r.random_wins >= 95
    assert r.double_cost_excess > 0


def test_no_edge_in_noise():
    """About 1 of 20 is expected by luck alone."""
    lucky = 0
    for seed in range(20):
        bars = make_bars(n_symbols=20, n_days=460, seed=seed)
        lucky += run_backtest(bars, make_securities(20), "1m").random_wins >= 95
    assert lucky <= 4


def test_periods_do_not_overlap_and_stop_before_the_exam(edge):
    bars, r = edge
    days = trading_days(bars)
    at = days.get_indexer(r.periods.as_of)
    assert (at[1:] - at[:-1] == 20).all()
    assert at[-1] + 20 < len(days) - 252
    exam = run_backtest(bars, make_securities(40), "1m", final_exam=True)
    first = days.get_indexer(exam.periods.as_of)
    assert first[0] + 1 == len(days) - 252
    assert first[-1] + 20 < len(days)


def test_exam_prices_never_change_the_main_test(edge):
    bars, r = edge
    changed = bars.copy()
    late = changed.date >= trading_days(bars)[-252]
    changed.loc[late, ["open", "high", "low", "close", "adjusted_close"]] *= 1.05
    pd.testing.assert_frame_equal(
        run_backtest(changed, make_securities(40), "1m").periods, r.periods
    )


def test_same_seed_repeats_exactly(edge):
    bars, r = edge
    assert run_backtest(bars, make_securities(40), "1m").random_wins == r.random_wins


def test_higher_cost_lowers_return(edge):
    bars, r = edge
    assert run_backtest(bars, make_securities(40), "1m", cost=0.01).total_return < r.total_return


def test_twelve_months_uses_one_list_a_year():
    r = run_backtest(make_bars(n_symbols=12, n_days=1100), make_securities(12), "12m")
    assert len(r.periods) == 2


def test_too_little_history_gives_no_periods():
    r = run_backtest(make_bars(n_symbols=5, n_days=300), make_securities(5), "1m")
    assert r.periods.empty and r.total_return == 0
    assert decide_status("1m", r, None) == "NOT_YET_PROVEN"
    assert decide_status("12m", r, None) == "LIMITED_EVIDENCE"


def result(wins=6, years=10, **changes):
    by_year = pd.DataFrame(
        {
            "year": range(2010, 2010 + years),
            "strategy": [0.2] * wins + [0.0] * (years - wins),
            "average_stock": 0.1,
        }
    )
    base = Result("1m", pd.DataFrame({"as_of": [1]}), by_year, 1.0, 0.5, 0.4, 95, 0.1, 0)
    return replace(base, **changes)


GOOD_EXAM = result()


@pytest.mark.parametrize(
    ("main", "exam", "beats", "status"),
    [
        (result(), GOOD_EXAM, True, "PASSED"),
        (result(total_return=0.5), GOOD_EXAM, True, "FAILED"),
        (result(), result(total_return=0.4), True, "FAILED"),
        (result(wins=5), GOOD_EXAM, True, "NOT_YET_PROVEN"),
        (result(random_wins=94), GOOD_EXAM, True, "NOT_YET_PROVEN"),
        (result(double_cost_excess=0.0), GOOD_EXAM, True, "NOT_YET_PROVEN"),
        (result(), None, True, "NOT_YET_PROVEN"),
        (result(wins=4, years=4), GOOD_EXAM, True, "NOT_YET_PROVEN"),
        (result(), GOOD_EXAM, False, "NOT_YET_PROVEN"),
        (result(), GOOD_EXAM, None, "NOT_YET_PROVEN"),
    ],
)
def test_status_rules(main, exam, beats, status):
    assert decide_status("1m", main, exam, beats) == status


def test_twelve_month_never_passes():
    assert decide_status("12m", result(), GOOD_EXAM, True) == "LIMITED_EVIDENCE"
    assert decide_status("12m", result(total_return=0.1), None, True) == "FAILED"
