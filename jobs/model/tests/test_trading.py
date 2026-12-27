import pandas as pd
import pytest
from helpers import bars_from

from stockexpert.sample import make_bars
from stockexpert.trading import simulate


def run(bars, day=1, days=3):
    return simulate(bars, ["A"], bars.date[day], days)[0]


def net(entry, exit_):
    return exit_ * 0.995 / (entry * 1.005) - 1


def test_costs_by_hand():
    t = run(bars_from([90, 95, 100, 105, 110, 115], opens=[90, 95, 100, 100, 105, 110]))
    assert t.status == "closed"
    assert (t.entry_price, t.exit_price) == (100, 110)
    assert t.net_return == pytest.approx(net(100, 110))


def test_never_buys_on_the_list_day():
    bars = bars_from([100.0] * 8)
    t = run(bars)
    assert t.entry_date == bars.date[2] and t.exit_date == bars.date[4]


def test_locked_up_open_is_not_bought():
    t = run(bars_from([100, 100, 110, 112, 112, 112], opens=[100, 100, 110, 110, 112, 112]))
    assert t.status == "not_bought"
    assert t.entry_price is None and t.net_return is None


def test_no_trading_on_entry_day_is_not_bought():
    bars = bars_from([100.0] * 8)
    bars.loc[2, "volume"] = 0
    assert run(bars).status == "not_bought"


def test_locked_down_delays_the_sale():
    closes = [100, 100, 100, 100, 90, 81, 80, 80]
    bars = bars_from(closes)
    t = run(bars)
    assert t.exit_date == bars.date[6] and t.exit_price == 80


def with_market(closes, days):
    others = [bars_from([50.0] * days, s) for s in ("B", "C", "D")]
    return pd.concat([bars_from(closes), *others], ignore_index=True)


def test_removed_company_counts_its_loss():
    """A stops trading at 80 while the market goes on."""
    bars = with_market([100, 100, 100, 95, 88, 80], 40)
    t = simulate(bars, ["A"], bars.date[1], 8)[0]
    assert t.status == "ended_early"
    assert t.net_return == pytest.approx(net(100, 80))


def test_one_silent_day_does_not_end_a_trade():
    bars = with_market([100, 100, 100, 95, 88, 80], 7)
    assert simulate(bars, ["A"], bars.date[1], 5)[0].status == "open"


def test_split_is_not_a_loss():
    bars = bars_from([100, 100, 100, 50, 50, 50], opens=[100, 100, 100, 50, 50, 50])
    bars["adjusted_close"] = 50.0
    assert run(bars).net_return == pytest.approx(net(50, 50))


def test_open_trade_shows_the_value_so_far():
    t = run(bars_from([100, 100, 100, 104], opens=[100, 100, 100, 100]), days=20)
    assert t.status == "open" and t.exit_date is None
    assert t.net_return == pytest.approx(net(100, 104))


def test_no_day_after_the_list_yet():
    bars = bars_from([100.0] * 3)
    t = simulate(bars, ["A"], bars.date[2], 20)[0]
    assert t.status == "open" and t.net_return is None and t.entry_price is None


def test_order_and_unknown_symbol():
    bars = make_bars(n_symbols=5, n_days=60)
    trades = simulate(bars, ["S003", "NONE", "S001"], bars.date[10], 20)
    assert [t.symbol for t in trades] == ["S003", "NONE", "S001"]
    assert trades[1].status == "not_bought"
