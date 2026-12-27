import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from stockexpert.eodhd import EodhdClient
from stockexpert.refresh import LIMIT, Refresher, common_day, last_close, merge


def at(text: str) -> datetime:
    """A time in Pakistan, as UTC."""
    return datetime.fromisoformat(text + "+05:00").astimezone(UTC)


def bar(day, close=100.0, **more):
    row = {"date": str(day), "open": close, "high": close, "low": close, "close": close}
    return row | {"adjusted_close": close, "volume": 1_000_000} | more


def weekdays(first: str, n: int) -> list[date]:
    d, out = date.fromisoformat(first), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


class World:
    """A pretend price service, with a clock and saved files."""

    def __init__(self, folder, symbols, saved_to="2026-12-24"):
        self.folder, self.asked, self.now = folder, [], at("2026-12-29 19:30")
        self.market = weekdays("2026-12-01", 60)
        self.published = date(2026, 12, 29)
        self.close, self.status = {}, 200
        folder.mkdir(parents=True, exist_ok=True)
        for s in symbols:
            rows = [bar(d) for d in self.market if str(d) <= saved_to]
            for kind, data in (("eod", rows), ("div", []), ("splits", [])):
                (folder / f"{kind}-{s}.json").write_text(json.dumps(data))

    def reply(self, request):
        kind, name = request.url.path.split("/")[-2:]
        s, first = name.removesuffix(".KAR"), request.url.params["from"]
        self.asked.append((kind, s))
        if self.status != 200:
            return httpx.Response(self.status)
        if kind != "eod":
            return httpx.Response(200, json=[])
        days = [d for d in self.market if first <= str(d) and d <= self.published]
        return httpx.Response(200, json=[bar(d, self.close.get((s, d), 100.0)) for d in days])

    def run(self, watch=()):
        http = httpx.Client(transport=httpx.MockTransport(self.reply))
        client = EodhdClient("KEY", http=http, wait=0, per_minute=10**6)
        self.asked = []
        return Refresher(self.folder, client, lambda: self.now).run(list(watch))

    def last(self, s):
        return json.loads((self.folder / f"eod-{s}.json").read_text())[-1]["date"]


def test_the_last_close_is_a_weekday_after_seven_in_the_evening():
    assert last_close(at("2026-12-29 19:01")) == date(2026, 12, 29)
    assert last_close(at("2026-12-29 18:59")) == date(2026, 12, 28)
    assert last_close(at("2026-12-28 09:00")) == date(2026, 12, 25)  # Monday morning: Friday
    assert last_close(at("2026-12-27 23:00")) == date(2026, 12, 25)  # Sunday


def test_merging_keeps_old_days_and_takes_the_newest_values():
    old = [bar("2026-12-23"), bar("2026-12-24", 100)]
    out = merge(old, [bar("2026-12-24", 101), bar("2026-12-28", 103)])
    assert [(r["date"], r["close"]) for r in out] == [
        ("2026-12-23", 100), ("2026-12-24", 101), ("2026-12-28", 103)]  # fmt: skip


def test_own_shares_come_first_and_the_limit_is_never_passed(tmp_path):
    names = [f"S{i:02}" for i in range(40)]
    w = World(tmp_path / "e", names)
    w.run(["S39", "S38"])
    assert w.asked[:2] == [("eod", "S39"), ("eod", "S38")]
    assert len(w.asked) == LIMIT
    assert w.last("S39") == "2026-12-29"
    w.now += timedelta(hours=1)
    w.run(["S39", "S38"])
    assert w.asked == []  # nothing is left today


def test_a_new_day_continues_with_the_oldest(tmp_path):
    names = [f"S{i:02}" for i in range(30)]
    w = World(tmp_path / "e", names)
    w.run(["S00"])
    first = {s for _, s in w.asked}
    w.now = at("2026-12-30 08:00")  # a new day for the service, before the next close
    w.run(["S00"])
    second = {s for _, s in w.asked}
    assert first.isdisjoint(second)
    assert first | second == set(names)


def test_failed_tries_count_and_nothing_saved_is_lost(tmp_path):
    w = World(tmp_path / "e", ["A", "B"])
    w.status = 402
    out = w.run(["A"])
    assert not out["changed"]
    assert "402" in out["problem"]
    assert "KEY" not in out["problem"]
    assert w.last("A") == "2026-12-24"
    assert json.loads((w.folder / "refresh.json").read_text())["used"]["n"] == len(w.asked) == 1


def test_late_prices_cost_one_request_and_are_tried_again(tmp_path):
    w = World(tmp_path / "e", [f"S{i}" for i in range(9)])
    w.published = date(2026, 12, 28)
    w.run(["S1", "S2"])
    assert len(w.asked) == 1
    w.now += timedelta(hours=1)
    w.run(["S1", "S2"])
    assert w.asked == []
    w.published, w.now = date(2026, 12, 29), at("2026-12-29 23:00")
    w.run(["S1", "S2"])
    assert w.last("S1") == w.last("S2") == "2026-12-29"


def test_a_holiday_is_accepted_the_next_morning(tmp_path):
    w = World(tmp_path / "e", ["A", "B"])
    w.published = date(2026, 12, 28)
    w.now = at("2026-12-30 08:00")
    w.run(["A"])
    w.now += timedelta(hours=11)  # 19:00 is the next close
    assert common_day(w.folder, ["A", "B"]) == date(2026, 12, 29)


def test_a_drop_at_the_opening_asks_for_dividends_and_a_big_one_for_splits(tmp_path):
    w = World(tmp_path / "e", ["A", "B", "C"])
    w.close |= {("A", date(2026, 12, 29)): 96.0, ("B", date(2026, 12, 29)): 50.0}
    w.run(["A", "B", "C"])
    extra = {x for x in w.asked if x[0] != "eod"}
    assert extra == {("div", "A"), ("div", "B"), ("splits", "B")}


def test_shares_that_hardly_trade_are_asked_once_a_month(tmp_path):
    w = World(tmp_path / "e", ["A", "SLOW"])
    rows = json.loads((w.folder / "eod-SLOW.json").read_text())
    (w.folder / "eod-SLOW.json").write_text(json.dumps([r | {"volume": 5} for r in rows]))
    w.run()
    assert ("eod", "SLOW") not in w.asked
    assert common_day(w.folder, ["A", "SLOW"]) == date(2026, 12, 29)
    w.now, w.published = at("2027-01-29 20:00"), date(2027, 1, 29)
    w.run()
    assert ("eod", "SLOW") in w.asked


def test_the_common_day_is_the_oldest_of_the_shares_that_trade(tmp_path):
    w = World(tmp_path / "e", [f"S{i:02}" for i in range(30)])
    assert common_day(w.folder, [f"S{i:02}" for i in range(30)]) == date(2026, 12, 24)
    w.run()
    assert common_day(w.folder, [f"S{i:02}" for i in range(30)]) == date(2026, 12, 24)


def test_a_broken_reply_is_not_saved(tmp_path):
    w = World(tmp_path / "e", ["A"])
    w.close[("A", date(2026, 12, 29))] = None
    out = w.run(["A"])
    assert w.last("A") == "2026-12-24"
    assert out["problem"]


@pytest.mark.parametrize("bad", ["../../.env", "a b", ""])
def test_strange_names_are_ignored(tmp_path, bad):
    w = World(tmp_path / "e", ["A"])
    w.run([bad, "UNKNOWN", "A"])
    assert w.asked[0] == ("eod", "A")


def test_before_the_close_enough_requests_are_kept_for_own_shares(tmp_path):
    names = [f"S{i:02}" for i in range(40)]
    w = World(tmp_path / "e", names)
    w.published = date(2026, 12, 28)
    w.now = at("2026-12-29 09:00")  # Tuesday morning, for Monday's prices
    w.run(["S39", "S38", "S37"])
    assert len(w.asked) == LIMIT - 4
    w.published, w.now = date(2026, 12, 29), at("2026-12-29 19:30")
    w.run(["S39", "S38", "S37"])
    assert [s for _, s in w.asked[:3]] == ["S39", "S38", "S37"]
    assert w.last("S37") == "2026-12-29"
