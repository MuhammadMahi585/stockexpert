from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from helpers import bars_from

from stockexpert.market import MarketSignal, market_signal
from stockexpert.plan import (
    LONG,
    SHORT,
    Market,
    Order,
    PlanState,
    Position,
    advance,
    average_share,
    compare_rules,
    continue_plan,
    decide,
    rebase,
    run_plan,
    stop_fraction,
)
from stockexpert.quality import trading_days
from stockexpert.ranking import rank_stocks
from stockexpert.sample import make_bars, make_securities

COST = 0.005


class Fixed(Market):
    """A market with a chosen signal, so its effect can be tested alone."""

    def __init__(self, bars, securities, level):
        super().__init__(bars, securities)
        self.level = level

    def signal(self, day):
        return MarketSignal(self.level, 0, ()) if self.level else None


def one(closes, opens=None, lows=None, volume=1_000_000):
    bars = bars_from(closes, opens=opens, lows=lows, volume=volume)
    return Market(bars, make_securities(1).assign(symbol="A")), bars.date


def buy(limit=102.0, stop=0.05, amount=0.10):
    return Order("A", "buy", "New share", amount, limit, stop)


def owned(**changes):
    p = Position("A", 0.001, 100.0, "2020-01-01", 0.05, 100.0, 100.0, 1, 1, 0.10)
    return PlanState(cash=0.9, positions={"A": replace(p, **changes)})


def go(state, market, day, rules=SHORT):
    return advance(state, market, day, rules, COST)


# ---- buying
def test_buys_at_the_open_with_costs():
    m, d = one([100, 101], opens=[100, 100])
    s, trades = go(PlanState(orders=[buy()]), m, d[1])
    p = s.positions["A"]
    assert p.units * 100 * 1.005 == pytest.approx(0.10)
    assert s.cash == pytest.approx(0.90)
    assert (p.entry_price, p.days_held) == (100, 1)
    assert trades[0]["side"] == "buy"


@pytest.mark.parametrize(("open_", "bought"), [(102.0, True), (102.1, False)])
def test_skips_a_high_opening(open_, bought):
    m, d = one([100, 102], opens=[100, open_])
    s, _ = go(PlanState(orders=[buy()]), m, d[1])
    assert ("A" in s.positions) == bought


def test_cannot_buy_when_locked_up_or_silent():
    m, d = one([100, 110], opens=[100, 110])
    assert not go(PlanState(orders=[buy(limit=200)]), m, d[1])[0].positions
    m, d = one([100, 100], volume=[1000, 0])
    assert not go(PlanState(orders=[buy()]), m, d[1])[0].positions


def test_never_spends_more_than_the_cash():
    m, d = one([100, 100])
    s, _ = go(PlanState(cash=0.04, orders=[buy(amount=1.5)]), m, d[1])
    assert s.cash == pytest.approx(0)


# ---- selling
def test_stop_loss_sells_at_the_stop():
    m, d = one([100, 96], opens=[100, 99], lows=[100, 94])
    s, trades = go(owned(), m, d[1])
    assert not s.positions and trades[0]["reason"] == "Stop loss reached"
    assert trades[0]["price"] == 95
    assert s.cash == pytest.approx(0.9 + 0.001 * 95 * 0.995)


def test_gap_below_the_stop_sells_at_the_open():
    m, d = one([100, 93], opens=[100, 92], lows=[100, 91])
    assert go(owned(), m, d[1])[1][0]["price"] == 92


def test_locked_down_cannot_sell_until_it_trades():
    m, d = one([100, 90, 88], opens=[100, 90, 89], lows=[100, 90, 87])
    s, trades = go(owned(), m, d[1])
    assert s.positions and not trades
    s, trades = go(s, m, d[2])
    assert not s.positions and trades[0]["price"] == 89


def test_stop_also_works_on_the_first_day():
    m, d = one([100, 97], opens=[100, 100], lows=[100, 94])
    _, trades = go(PlanState(orders=[buy()]), m, d[1])
    assert [t["side"] for t in trades] == ["buy", "sell"]
    assert trades[1]["price"] == pytest.approx(95)


@pytest.mark.parametrize(("held", "sold"), [(18, False), (19, True)])
def test_time_limit_sells_at_the_close(held, sold):
    m, d = one([100, 104], opens=[100, 101])
    s, trades = go(owned(days_held=held), m, d[1])
    assert ("A" not in s.positions) == sold
    if sold:
        assert trades[0]["price"] == 104 and trades[0]["reason"] == "Held for 20 trading days"


def test_long_safety_exit_follows_the_highest_price():
    m, d = one(
        [150, 160, 150, 140, 130, 121],
        opens=[150, 152, 158, 148, 138, 128],
        lows=[150, 151, 149, 139, 129, 119],
    )
    s = owned(stop=None, high=150.0, price=150.0)
    for day in d[1:5]:
        s, trades = go(s, m, day, LONG)
        assert not trades and s.positions["A"].high == 160
    s, trades = go(s, m, d[5], LONG)
    assert trades[0]["price"] == 120 and trades[0]["reason"] == "Fell 25% from its highest price"


def test_dead_share_is_closed_at_its_last_price():
    others = pd.concat([bars_from([50.0] * 40, x) for x in ("B", "C", "D")])
    bars = pd.concat([bars_from([100.0, 80.0]), others], ignore_index=True)
    m = Market(bars, make_securities(1).assign(symbol="A"))
    s = owned(stop=0.5)
    trades = []
    for day in trading_days(bars)[1:]:
        s, t = go(s, m, day, LONG)
        trades += t
    assert len(trades) == 1 and trades[0]["price"] == 80 and not s.positions


# ---- decisions
@pytest.fixture(scope="module")
def bars():
    return make_bars(n_days=330)


@pytest.fixture(scope="module")
def day(bars):
    return trading_days(bars)[-1]


def orders(bars, day, rules, level="invest", state=None):
    return decide(state or PlanState(), Fixed(bars, make_securities(), level), day, rules)


def test_new_short_plan(bars, day):
    o = orders(bars, day, SHORT)
    assert len(o) == 10 and {x.side for x in o} == {"buy"}
    for x in o:
        close = bars[(bars.symbol == x.symbol) & (bars.date == day)].adjusted_close.iloc[0]
        assert x.limit == pytest.approx(close * 1.02)
        assert 0.04 <= x.stop <= 0.12
        assert x.amount == pytest.approx(min(0.10, 0.01 / x.stop))


@pytest.mark.parametrize(("level", "factor"), [("invest", 1), ("slow", 0.5), (None, 1)])
def test_signal_changes_the_size(bars, day, level, factor):
    full, now = orders(bars, day, SHORT), orders(bars, day, SHORT, level)
    assert [x.amount for x in now] == pytest.approx([x.amount * factor for x in full])


def test_wait_buys_nothing_but_only_in_the_short_plan(bars, day):
    assert orders(bars, day, SHORT, "wait") == []
    assert len(orders(bars, day, LONG, "wait")) == 10


def test_replaces_with_the_best_share_not_owned_or_cooling(bars, day):
    ranked = Market(bars, make_securities()).ranked(day, "1m").symbol.tolist()
    p = owned().positions["A"]
    state = PlanState(
        positions={s: replace(p, symbol=s) for s in ranked[:9]}, cooling={ranked[9]: 5}
    )
    assert [x.symbol for x in orders(bars, day, SHORT, state=state)] == [ranked[10]]


def test_cooling_lasts_twenty_days():
    m, d = one([100.0] * 25, lows=[100.0, 90.0] + [100.0] * 23)
    s, _ = go(owned(), m, d[1])
    assert s.cooling == {"A": 20}
    for x in d[2:21]:
        s, _ = go(s, m, x)
    assert s.cooling == {"A": 1}
    assert go(s, m, d[21])[0].cooling == {}


def test_long_plan_spreads_sectors_and_buys_a_third(bars, day):
    o = orders(bars, day, LONG)
    sectors = make_securities().set_index("symbol").sector[[x.symbol for x in o]]
    assert len(o) == 10 and sectors.value_counts().max() == 2
    assert all(x.amount == pytest.approx(0.10 / 3) for x in o)


def test_missing_sectors_count_as_one(bars, day):
    m = Fixed(bars, make_securities().assign(sector="Unknown"), "invest")
    assert len(decide(PlanState(), m, day, LONG)) == 2


def test_later_parts_come_every_twenty_days(bars, day):
    p = replace(owned(stop=None).positions["A"], symbol="S000")
    for held, parts, expected in ((19, 1, 0), (20, 1, 1), (39, 2, 0), (40, 2, 1), (90, 3, 0)):
        state = PlanState(positions={"S000": replace(p, days_held=held, parts=parts)}, days=held)
        got = [x for x in orders(bars, day, LONG, state=state) if x.symbol == "S000"]
        assert len(got) == expected, (held, parts)


def test_review_sells_only_outside_the_top_30():
    bars = make_bars(n_symbols=40, n_days=330)
    day = trading_days(bars)[-1]
    m = Market(bars, make_securities(40))
    ranked = m.ranked(day, "12m").symbol.tolist()
    p = replace(owned(stop=None).positions["A"], parts=3, days_held=63)
    held = {s: replace(p, symbol=s) for s in (ranked[29], ranked[30])}
    assert decide(PlanState(positions=held, days=62), m, day, LONG) == []
    o = decide(PlanState(positions=held, days=63), m, day, LONG)
    assert [x.symbol for x in o if x.side == "sell"] == [ranked[30]]
    assert len([x for x in o if x.side == "buy"]) == 9
    assert ranked[30] not in [x.symbol for x in o if x.side == "buy"]


def test_stop_fraction_limits():
    calm, wild = bars_from([100.0] * 300, "A"), bars_from([100.0, 107.0] * 150, "B")
    m = pd.concat([calm, wild], ignore_index=True)
    s = stop_fraction(m, m.date.max(), ["A", "B"])
    assert s.to_dict() == {"A": 0.04, "B": 0.12}


def test_window_gives_the_same_list_as_the_full_history():
    bars = make_bars(n_days=700)
    m, day = Market(bars, make_securities()), trading_days(bars)[650]
    for horizon in ("1m", "12m"):
        full = rank_stocks(bars, make_securities(), day, horizon)
        pd.testing.assert_frame_equal(m.ranked(day, horizon), full)
    assert m.signal(day) == market_signal(bars, day)


# ---- whole plan
@pytest.mark.parametrize("rules", [SHORT, LONG])
def test_plan_money_always_adds_up(rules):
    bars = make_bars(n_days=420)
    m, days = Market(bars, make_securities()), trading_days(bars)
    state = PlanState(last_date=days[260], orders=[])
    state = replace(state, orders=decide(state, m, days[260], rules))
    for day in days[261:]:
        state, _, _ = continue_plan(state, m, rules, day)
        assert state.cash >= -1e-9
        assert len(state.positions) <= 10
        assert state.last_date == day
    assert state.positions


def test_future_prices_never_change_the_plan():
    bars = make_bars(n_days=400)
    days = trading_days(bars)
    a = run_plan(Market(bars, make_securities()), SHORT, days[260], days[330])
    b = run_plan(
        Market(bars[bars.date <= days[330]], make_securities()), SHORT, days[260], days[330]
    )
    pd.testing.assert_series_equal(a.equity, b.equity)


def test_days_in_one_go_or_one_by_one_are_the_same():
    bars = make_bars(n_days=300)
    days, sec = trading_days(bars), make_securities()
    start, _, _ = continue_plan(PlanState(), Market(bars, sec), SHORT, days[270])
    once, _, _ = continue_plan(start, Market(bars, sec), SHORT, days[299])
    step = start
    for day in days[271:300]:
        step = PlanState.from_json(step.to_json())
        step, _, _ = continue_plan(step, Market(bars[bars.date <= day], sec), SHORT, day)
    # Money is added up in a different order, so only the last decimals may differ.
    assert step.cash == pytest.approx(once.cash, rel=1e-9)
    assert step.positions.keys() == once.positions.keys()
    assert [o.symbol for o in step.orders] == [o.symbol for o in once.orders]
    assert (step.cooling, step.days, step.last_date) == (once.cooling, once.days, once.last_date)
    for symbol, p in step.positions.items():
        assert p.units == pytest.approx(once.positions[symbol].units, rel=1e-9)
        assert p.entry_price == pytest.approx(once.positions[symbol].entry_price, rel=1e-9)


def test_new_dividend_does_not_trigger_a_stop():
    """After a dividend the provider lowers all old adjusted prices."""
    m, d = one([100.0, 100.0, 100.0])
    s, _ = go(PlanState(orders=[buy()]), m, d[1])
    lower = m.bars.assign(adjusted_close=m.bars.adjusted_close * 0.9)
    lower_market = Market(lower, m.securities)
    s = rebase(s, lower_market)
    assert s.positions["A"].entry_price == pytest.approx(90)
    value = s.cash + s.positions["A"].units * 90
    assert value == pytest.approx(1 - 0.1 * (1 - 1 / 1.005))
    s, trades = go(s, lower_market, d[2])
    assert s.positions and not trades


def test_compare_rules_lists_every_version():
    bars = make_bars(n_symbols=12, n_days=330)
    t = compare_rules(bars, make_securities(12), "short")
    assert t.version.tolist() == ["all rules", "no stop loss", "no market signal", "neither"]
    assert t.columns.tolist() == [
        "version", "total_return", "average_share", "largest_fall", "trades",
    ]  # fmt: skip
    assert np.isfinite(t.total_return).all() and t.average_share.nunique() == 1
    assert compare_rules(bars, make_securities(12), "long").version.tolist() == [
        "all rules",
        "no safety exit",
    ]


# ---- found in review
def test_split_after_a_silent_day_is_not_a_loss():
    m, d = one([100.0, 100.0, 100.0, 50.0], opens=[100, 100, 100, 50], volume=[1000, 1000, 0, 1000])
    s, _ = go(PlanState(orders=[buy()]), m, d[1])
    s, _ = go(s, m, d[2])
    assert s.positions["A"].silent == 1
    after = m.bars.assign(adjusted_close=[50.0, 50.0, 50.0, 50.0])
    market = Market(after, m.securities)
    s = rebase(s, market)
    assert s.value == pytest.approx(1 - 0.1 * (1 - 1 / 1.005))
    s, trades = go(s, market, d[3])
    assert s.positions and not trades


def test_blocked_sale_is_tried_again():
    m, d = one([100, 90, 88], opens=[100, 90, 89])
    s = owned(stop=None, parts=3, days_held=10)
    s = replace(s, days=5, orders=[Order("A", "sell", "No longer in the top 30", close=100.0)])
    s, trades = go(s, m, d[1], LONG)
    assert not trades and "A" in s.positions
    s = replace(s, orders=decide(s, m, d[1], LONG))
    assert [(o.side, o.reason) for o in s.orders] == [("sell", "No longer in the top 30")]
    s, trades = go(s, m, d[2], LONG)
    assert not s.positions and trades[0]["price"] == 89


def test_blocked_sale_never_leads_to_eleven_shares():
    m, d = one([100, 100])
    p = owned(stop=None, parts=3).positions["A"]
    full = PlanState(cash=0.5, positions={f"X{i}": replace(p, symbol=f"X{i}") for i in range(10)})
    s, _ = go(replace(full, orders=[buy()]), m, d[1], LONG)
    assert "A" not in s.positions and len(s.positions) == 10


def test_review_without_any_ranking_sells_nothing():
    bars = make_bars(n_days=100)
    day = trading_days(bars)[-1]
    p = replace(owned(stop=None, parts=3).positions["A"], symbol="S000")
    state = PlanState(positions={"S000": p}, days=63)
    assert decide(state, Market(bars, make_securities()), day, LONG) == []


def test_last_day_is_announced_the_evening_before():
    m, d = one([100.0, 101.0, 102.0])
    s, _ = go(owned(days_held=18), m, d[1])
    orders = decide(s, m, d[1], SHORT)
    assert [(o.side, o.at, o.reason) for o in orders] == [
        ("sell", "close", "Held for 20 trading days")
    ]
    s, trades = go(replace(s, orders=orders), m, d[2])
    assert not s.positions and trades[0]["price"] == 102


def test_place_after_a_safety_exit_stays_empty_until_the_review(bars, day):
    m, d = one([100.0, 74.0], opens=[100.0, 95.0], lows=[100.0, 74.0])
    s, trades = go(replace(owned(stop=None, parts=3), days=0), m, d[1], LONG)
    assert trades and s.resting == 1
    assert len(orders(bars, day, LONG, state=replace(s, days=2))) == 9
    s, _ = go(replace(s, days=62), m, d[1], LONG)
    assert s.resting == 0


def test_average_share_gains_nothing_from_a_bouncing_price():
    bars = make_bars(n_symbols=4, n_days=300)
    flat = np.tile([10.0, 10.5], 150)
    for c in ("open", "high", "low", "close", "adjusted_close"):
        bars[c] = np.tile(flat, 4)
    bars["volume"] = 5_000_000
    m = Market(bars, make_securities(4))
    a = average_share(m, "1m", m.days[130], m.days[290], 20)
    assert a.iloc[0] == 1 and a.iloc[-1] == pytest.approx(1)


def test_average_share_by_hand():
    bars = make_bars(n_symbols=6, n_days=200)
    m = Market(bars, make_securities(6))
    a = average_share(m, "1m", m.days[150], m.days[170], 20)
    p = bars.pivot(index="date", columns="symbol", values="adjusted_close")
    assert a.iloc[-1] == pytest.approx((p.loc[m.days[170]] / p.loc[m.days[150]]).mean())
