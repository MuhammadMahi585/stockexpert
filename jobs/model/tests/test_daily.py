from datetime import timedelta

import pandas as pd
import pytest

from stockexpert.daily import run_daily
from stockexpert.eodhd import DownloadError
from stockexpert.plan import PlanState
from stockexpert.quality import trading_days
from stockexpert.sample import make_bars, make_securities

BARS = make_bars(n_symbols=25, n_days=300)
DAYS = [d.date() for d in trading_days(BARS)]


class Client:
    def __init__(self, bars=BARS, failing=(), list_fails=False):
        self.bars, self.failing, self.list_fails = bars, failing, list_fails
        self.asked = []

    def list_symbols(self, delisted=False):
        if self.list_fails:
            raise DownloadError("list: status 500")
        return make_securities(25).drop(columns="sector")

    def get_bars(self, symbol, start):
        self.asked.append(symbol)
        if symbol in self.failing:
            raise DownloadError(f"{symbol}: status 500")
        b = self.bars
        return b[(b.symbol == symbol) & (b.date >= pd.Timestamp(start))].reset_index(drop=True)


class MemoryStore:
    """Keeps what the job saves."""

    def __init__(self):
        self.days, self.jobs, self.results, self.plans = {}, [], [], {}
        self.prices = None

    def start_job(self, as_of):
        self.jobs.append({"status": "running"})
        return len(self.jobs) - 1

    def finish_job(self, job_id, status, problems, stock_count=None):
        self.jobs[job_id] = {"status": status, "problems": problems, "count": stock_count}

    def last_stock_count(self):
        done = [j["count"] for j in self.jobs if j["status"] == "published"]
        return done[-1] if done else None

    def last_published(self, version):
        return max(self.days, default=None)

    def save_securities(self, securities):
        self.saved = securities

    def securities(self):
        return self.saved.assign(sector=make_securities(25).sector)

    def save_prices(self, bars):
        self.prices = bars

    def plan_state(self, version, plan):
        return self.plans.get(plan, PlanState())

    def publish(self, version, day):
        self.days[day.as_of] = day
        self.plans = {n: state for n, (state, _) in day.plans.items()}
        return True

    def open_picks(self):
        rows = [
            {"run_id": i * 2 + j, "as_of": d, "horizon": h, "symbol": s}
            for i, (d, day) in enumerate(self.days.items())
            for j, (h, ranked) in enumerate(day.lists.items())
            for s in ranked.symbol[:10]
        ]
        return pd.DataFrame(rows, columns=["run_id", "as_of", "horizon", "symbol"])

    def run_symbols(self, run_id):
        day = list(self.days.values())[run_id // 2]
        return list(day.lists.values())[run_id % 2].symbol.tolist()

    def save_results(self, results):
        self.results.append(results)


def until(day):
    return BARS[BARS.date <= pd.Timestamp(day)]


@pytest.fixture
def store():
    return MemoryStore()


def test_normal_day(store):
    assert run_daily(Client(), store, DAYS[-1], "v1") == "published"
    day = store.days[DAYS[-1]]
    assert {h: len(r) for h, r in day.lists.items()} == {"1m": 25, "12m": 25}
    assert day.signal is not None
    assert set(day.plans) == {"short", "long"}
    assert len(day.plans["long"][0].orders) == 10
    assert store.prices is not None
    assert store.jobs == [{"status": "published", "problems": [], "count": 25}]


def test_holiday(store):
    run_daily(Client(until(DAYS[-1])), store, DAYS[-1], "v1")
    assert run_daily(Client(), store, DAYS[-1] + timedelta(days=1), "v1") == "no_new_day"
    assert len(store.days) == 1 and store.jobs[-1]["status"] == "no_new_day"


def test_run_twice(store):
    run_daily(Client(), store, DAYS[-1], "v1")
    assert run_daily(Client(), store, DAYS[-1], "v1") == "already_done"
    assert len(store.days) == 1


def test_bad_prices_publish_nothing(store):
    bad = BARS.copy()
    bad.loc[bad.index[-1], "close"] = 0
    assert run_daily(Client(bad), store, DAYS[-1], "v1") == "bad_data"
    assert not store.days and store.prices is None
    assert "zero" in store.jobs[0]["problems"][0]


def test_share_list_cannot_be_downloaded(store):
    assert run_daily(Client(list_fails=True), store, DAYS[-1], "v1") == "bad_data"
    assert store.jobs[0]["problems"] == ["list: status 500"]


@pytest.mark.parametrize(
    ("failing", "result"), [(["S001"], "published"), (["S001", "S002"], "bad_data")]
)
def test_failed_downloads(store, failing, result):
    """1 of 25 is 4%; 2 of 25 is 8%. The limit is 5%."""
    assert run_daily(Client(failing=failing), store, DAYS[-1], "v1") == result
    assert "S001" in " ".join(store.jobs[0]["problems"])


def test_old_prices_are_not_published(store):
    late = DAYS[-1] + timedelta(days=5)
    assert run_daily(Client(), store, late, "v1") == "bad_data"
    assert not store.days


def test_prices_after_today_are_ignored(store):
    assert run_daily(Client(), store, DAYS[-3], "v1") == "published"
    assert list(store.days) == [DAYS[-3]]


def test_older_picks_get_results(store):
    run_daily(Client(until(DAYS[-30])), store, DAYS[-30], "v1")
    first = store.results[-1]
    assert (first.status == "open").all() and first.net_return.isna().all()
    run_daily(Client(), store, DAYS[-1], "v1")
    r = store.results[-1].set_index(["run_id", "symbol"]).loc[0]
    assert set(r.status) <= {"closed", "not_bought"} and (r.status == "closed").any()
    assert r.benchmark_return.nunique() == 1
    assert (store.results[-1].query("run_id == 1").status == "open").all()


def test_missed_days_are_replayed(store):
    steps = MemoryStore()
    run_daily(Client(until(DAYS[-6])), store, DAYS[-6], "v1")
    run_daily(Client(until(DAYS[-6])), steps, DAYS[-6], "v1")
    for d in DAYS[-5:]:
        run_daily(Client(until(d)), steps, d, "v1")
    run_daily(Client(), store, DAYS[-1], "v1")
    for name in ("short", "long"):
        assert store.plans[name].days == steps.plans[name].days == 5
        assert store.plans[name].cash == pytest.approx(steps.plans[name].cash, rel=1e-9)


def test_shares_removed_from_the_list_are_still_downloaded(store):
    run_daily(Client(until(DAYS[-6])), store, DAYS[-6], "v1")
    client = Client()
    client.list_symbols = lambda: make_securities(25).drop(columns="sector")[1:]
    run_daily(client, store, DAYS[-1], "v1")
    assert "S000" in client.asked


def test_unexpected_error_is_recorded_and_raised(store):
    store.publish = lambda *a: 1 / 0
    with pytest.raises(ZeroDivisionError):
        run_daily(Client(), store, DAYS[-1], "v1")
    assert store.jobs[0]["status"] == "error"
    assert store.jobs[0]["problems"] == ["ZeroDivisionError"]
