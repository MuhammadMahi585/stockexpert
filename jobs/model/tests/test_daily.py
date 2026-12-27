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
    def __init__(self, bars=BARS, failing=(), list_fails=False, gone=()):
        self.bars, self.failing, self.list_fails = bars, failing, list_fails
        self.gone, self.asked, self.start = gone, [], None

    def list_symbols(self, delisted=False):
        if self.list_fails:
            raise DownloadError("list: status 500")
        listed = make_securities(25).drop(columns="sector")
        return listed[~listed.symbol.isin(self.gone)]

    def get_bars(self, symbol, start):
        self.asked.append(symbol)
        self.start = start
        if symbol in self.failing:
            raise DownloadError(f"{symbol}: status 500", 500)
        b = self.bars
        return b[(b.symbol == symbol) & (b.date >= pd.Timestamp(start))].reset_index(drop=True)


class MemoryStore:
    """Keeps what the job saves."""

    def __init__(self, sectors=True):
        self.sectors = sectors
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
        return self.saved.assign(sector=make_securities(25).sector if self.sectors else None)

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

    def run_symbols(self, run_ids):
        days = list(self.days.values())
        return {r: list(days[r // 2].lists.values())[r % 2].symbol.tolist() for r in run_ids}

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
    bad.loc[bad.index[::50], "close"] = 0
    assert run_daily(Client(bad), store, DAYS[-1], "v1") == "bad_data"
    assert not store.days and store.prices is None
    assert "broken rows" in store.jobs[0]["problems"][0]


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
    client = Client(gone=["S000"])
    run_daily(client, store, DAYS[-1], "v1")
    assert "S000" in client.asked


def test_unexpected_error_is_recorded_and_raised(store):
    store.publish = lambda *a: 1 / 0
    with pytest.raises(ZeroDivisionError):
        run_daily(Client(), store, DAYS[-1], "v1")
    assert store.jobs[0]["status"] == "error"
    assert store.jobs[0]["problems"] == ["ZeroDivisionError"]


# ---- found in review
def few_today(n):
    keep = [f"S{i:03d}" for i in range(n)]
    return BARS[(BARS.date < BARS.date.max()) | BARS.symbol.isin(keep)]


def test_half_finished_day_waits_and_is_published_later(store):
    run_daily(Client(until(DAYS[-2])), store, DAYS[-2], "v1")
    assert run_daily(Client(few_today(3)), store, DAYS[-1], "v1") == "no_new_day"
    assert "not complete" in store.jobs[-1]["problems"][0]
    assert list(store.days) == [DAYS[-2]]
    assert (store.results[-1].status == "open").all()
    assert run_daily(Client(), store, DAYS[-1], "v1") == "published"


def test_one_broken_row_does_not_stop_the_day(store):
    bad = BARS.copy()
    bad.loc[500, "close"] = 0
    assert run_daily(Client(bad), store, DAYS[-1], "v1") == "published"
    assert "S001" in store.jobs[0]["problems"][0]


def test_failed_download_never_changes_a_pick(store):
    run_daily(Client(until(DAYS[-5])), store, DAYS[-5], "v1")
    plan = {s for p in store.plans.values() for s in [*p.positions, *(o.symbol for o in p.orders)]}
    picked = [s for s in store.open_picks().symbol if s not in plan]
    symbol = picked[0] if picked else None
    if symbol is None:  # every pick is also in a plan, so the plans are emptied for this test
        store.plans, symbol = {}, store.open_picks().symbol[0]
    assert run_daily(Client(failing=[symbol]), store, DAYS[-1], "v1") == "published"
    assert symbol not in set(store.results[-1].symbol)


def test_day_waits_when_a_plan_share_cannot_be_downloaded(store):
    run_daily(Client(until(DAYS[-5])), store, DAYS[-5], "v1")
    symbol = store.plans["long"].orders[0].symbol
    assert run_daily(Client(failing=[symbol]), store, DAYS[-1], "v1") == "bad_data"
    assert symbol in store.jobs[-1]["problems"][0]
    assert store.plans["long"].last_date.date() == DAYS[-5]


def test_removed_share_that_the_provider_forgot_does_not_block(store):
    run_daily(Client(until(DAYS[-5])), store, DAYS[-5], "v1")
    symbol = store.plans["long"].orders[0].symbol
    client = Client(gone=[symbol])
    get = client.get_bars

    def forgotten(s, start):
        if s == symbol:
            raise DownloadError(f"{s}: status 404", 404)
        return get(s, start)

    client.get_bars = forgotten
    assert run_daily(client, store, DAYS[-1], "v1") == "published"
    assert symbol not in set(store.results[-1].query("run_id < 2").symbol)


def test_old_plan_gets_enough_history(store):
    run_daily(Client(until(DAYS[-40])), store, DAYS[-40], "v1")
    client = Client()
    run_daily(client, store, DAYS[-1], "v1")
    assert client.start <= DAYS[-40] - timedelta(days=430)


def test_list_after_the_opening_is_marked_late(store):
    client = Client(until(DAYS[-2]))
    assert run_daily(client, store, DAYS[-2] + timedelta(days=1), "v1") == "published"
    assert store.days[DAYS[-2]].late is False
    other = MemoryStore()
    run_daily(client, other, DAYS[-2] + timedelta(days=1), "v1", after_open=True)
    assert other.days[DAYS[-2]].late is True
    assert "late" in " ".join(other.jobs[0]["problems"])
    today = MemoryStore()
    run_daily(Client(), today, DAYS[-1], "v1", after_open=True)
    assert today.days[DAYS[-1]].late is False


def test_long_plan_waits_for_sectors():
    store = MemoryStore(sectors=False)
    assert run_daily(Client(), store, DAYS[-1], "v1") == "published"
    assert set(store.plans) == {"short"}
    assert "sectors" in store.jobs[0]["problems"][0]


def test_provider_that_stopped_updating_is_an_error(store):
    run_daily(Client(), store, DAYS[-1], "v1")
    assert run_daily(Client(), store, DAYS[-1] + timedelta(days=21), "v1") == "bad_data"


def test_average_keeps_shares_that_left_the_market(store):
    run_daily(Client(until(DAYS[-6])), store, DAYS[-6], "v1")
    ranked = store.run_symbols([0])[0]
    client = Client(gone=[ranked[-1]])
    run_daily(client, store, DAYS[-1], "v1")
    assert ranked[-1] in client.asked


def test_losing_run_does_not_claim_the_list(store):
    store.publish = lambda *a: False
    assert run_daily(Client(), store, DAYS[-1], "v1") == "already_done"
