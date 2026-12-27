from dataclasses import replace
from datetime import date

import pandas as pd
import psycopg
import pytest
from conftest import TABLES
from helpers import bars_from

from stockexpert.backtest import run_backtest
from stockexpert.market import market_signal
from stockexpert.plan import PLANS, Market, Order, PlanState, compare_rules, continue_plan
from stockexpert.sample import make_bars, make_securities
from stockexpert.store import Day, Store


def query(dsn, sql, *args):
    with psycopg.connect(dsn) as c:
        return c.execute(sql, args).fetchall()


def count(dsn, table):
    return query(dsn, f"select count(*) from {table}")[0][0]


@pytest.fixture(scope="module")
def day():
    bars = make_bars(n_symbols=15, n_days=300)
    market, as_of = Market(bars, make_securities(15)), bars.date.max()
    plans = {n: continue_plan(PlanState(), market, r, as_of)[:2] for n, r in PLANS.items()}
    lists = {h: market.ranked(as_of, h) for h in ("1m", "12m")}
    return Day(as_of.date(), lists, market_signal(bars, as_of), plans)


@pytest.fixture
def store(dsn):
    s = Store(dsn)
    s.save_securities(make_securities(15))
    return s


def test_publishing_twice_keeps_one_list(dsn, store, day):
    assert store.publish("v1", day) is True
    assert store.publish("v1", day) is False
    assert count(dsn, "ranking_runs") == 2
    assert count(dsn, "rankings") == 30
    assert count(dsn, "picks") == 20
    assert count(dsn, "market_signals") == 1
    assert count(dsn, "plan_states") == 2
    orders = sum(len(state.orders) for state, _ in day.plans.values())
    assert orders > 0 and count(dsn, "plan_actions") == orders
    assert store.last_published("v1") == day.as_of
    assert store.last_published("v2") is None


def test_a_failure_in_the_middle_saves_nothing(dsn, store, day):
    broken = Day(day.as_of, day.lists, day.signal, {"short": (None, [])})
    with pytest.raises(AttributeError):
        store.publish("v1", broken)
    for table in ("ranking_runs", "rankings", "picks", "market_signals", "plan_states"):
        assert count(dsn, table) == 0, table
    assert store.publish("v1", day) is True
    assert count(dsn, "picks") == 20


@pytest.mark.parametrize("table", ["picks", "plan_actions"])
@pytest.mark.parametrize(
    "sql", ["update {} set symbol = 'X'", "delete from {}", "truncate {} cascade"]
)
def test_record_cannot_be_changed(dsn, store, day, table, sql):
    store.publish("v1", day)
    with pytest.raises(psycopg.errors.RaiseException, match=f"{table} cannot be changed"):
        query(dsn, sql.format(table))
    assert count(dsn, table) > 0


def test_browser_roles_can_read_nothing(dsn, store, day):
    store.publish("v1", day)
    with psycopg.connect(dsn) as c:
        found = c.execute(
            "select relname, relrowsecurity from pg_class "
            "where relnamespace = 'public'::regnamespace and relkind = 'r' order by 1"
        ).fetchall()
        assert found == [(t, True) for t in sorted([*TABLES, "invited_emails", "profiles"])]
        c.execute("create role reader")
        c.execute("grant usage on schema public to reader")
        c.execute("grant select on all tables in schema public to reader")
        c.execute("set role reader")
        for table in TABLES:
            assert c.execute(f"select count(*) from {table}").fetchone()[0] == 0, table
        c.rollback()


def test_same_prices_twice_keep_the_newest_values(dsn, store):
    bars = make_bars(n_symbols=3, n_days=40)
    store.save_prices(bars)
    store.save_prices(bars.assign(adjusted_close=bars.adjusted_close * 0.9))
    assert count(dsn, "daily_prices") == 120
    saved = query(dsn, "select adjusted_close from daily_prices order by symbol, date limit 1")
    assert saved[0][0] == pytest.approx(bars.adjusted_close[0] * 0.9)


def test_only_five_years_of_prices_are_kept(dsn, store):
    old = bars_from([10.0, 11.0], "S000", start="2015-01-01")
    store.save_prices(pd.concat([old, bars_from([12.0], "S000", start="2024-01-01")]))
    assert query(dsn, "select date from daily_prices") == [(date(2024, 1, 1),)]


def test_download_never_removes_a_sector(store):
    store.save_securities(make_securities(3).drop(columns="sector").assign(name="New name"))
    saved = store.securities().set_index("symbol")
    assert saved.loc["S001", ["name", "sector"]].tolist() == ["New name", "Sector 1"]
    store.save_securities(make_securities(3)[1:])
    assert not store.securities().set_index("symbol").active["S000"]


def test_set_sectors_reports_unknown_symbols(store):
    assert store.set_sectors({"S001": "Cement", "NOPE": "Banks"}) == ["NOPE"]
    assert store.securities().set_index("symbol").sector["S001"] == "Cement"


def test_plan_state_comes_back_unchanged(store, day):
    assert store.plan_state("v1", "short") == PlanState()
    store.publish("v1", day)
    assert store.plan_state("v1", "short").to_json() == day.plans["short"][0].to_json()


def test_open_picks_and_results(dsn, store, day):
    store.publish("v1", day)
    picks = store.open_picks()
    assert len(picks) == 20
    ranked = store.run_symbols(sorted(set(picks.run_id)))
    assert len(ranked) == 2
    assert all(set(r) == {f"S{i:03d}" for i in range(15)} for r in ranked.values())
    assert store.run_symbols([]) == {}
    first = picks.iloc[0]
    row = {
        "run_id": first.run_id, "symbol": first.symbol, "entry_date": date(2026, 1, 2),
        "entry_price": 10.0, "exit_date": None, "exit_price": None, "net_return": 0.01,
        "benchmark_return": 0.02, "status": "open",
    }  # fmt: skip
    store.save_results(pd.DataFrame([row]))
    assert len(store.open_picks()) == 20
    missing = {"entry_date": None, "entry_price": None, "net_return": None}
    store.save_results(pd.DataFrame([row | missing | {"status": "not_bought"}]))
    assert query(dsn, "select status, entry_price from pick_results") == [("open", 10.0)]
    store.save_results(pd.DataFrame([row | {"status": "closed", "net_return": 0.03}]))
    assert len(store.open_picks()) == 19
    assert query(dsn, "select status, net_return from pick_results") == [("closed", 0.03)]


def test_jobs(dsn, store):
    assert store.last_stock_count() is None
    a = store.start_job(date(2026, 1, 1))
    store.finish_job(a, "published", ["one warning"], 480)
    b = store.start_job(date(2026, 1, 2))
    store.finish_job(b, "bad_data", ["broken"], 200)
    assert store.last_stock_count() == 480
    assert query(dsn, "select status, problems from job_runs order by id") == [
        ("published", ["one warning"]),
        ("bad_data", ["broken"]),
    ]


def test_backtest_updates_the_status(dsn, store, day):
    store.publish("v1", day)
    assert query(dsn, "select distinct status from model_versions") == [("NOT_YET_PROVEN",)]
    bars = make_bars(n_symbols=15, n_days=460)
    result = run_backtest(bars, make_securities(15), "1m")
    plans = compare_rules(bars, make_securities(15), "short", bars.date.unique()[150])
    store.save_backtest("v1", result, "FAILED", plans, exam=False)
    assert query(dsn, "select horizon, status from model_versions order by 1") == [
        ("12m", "NOT_YET_PROVEN"),
        ("1m", "FAILED"),
    ]
    assert count(dsn, "backtests") == 1


def test_late_lists_and_closing_orders_are_marked(dsn, store, day):
    state = replace(day.plans["short"][0], orders=[Order("S001", "sell", "Last day", at="close")])
    store.publish("v1", replace(day, late=True, plans={"short": (state, [])}))
    assert query(dsn, "select distinct late from ranking_runs") == [(True,)]
    assert query(dsn, "select symbol, at from plan_actions") == [("S001", "close")]
