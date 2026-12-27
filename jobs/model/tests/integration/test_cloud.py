"""Two folders, as on GitHub and on the website's computer, that share prices through Supabase."""

import json
import os
import threading
from datetime import date

import httpx
import psycopg
import pytest
from psycopg.types.json import Jsonb
from test_refresh import World, at, bar

from stockexpert.cloud import merge_states, publish, update
from stockexpert.eodhd import EodhdClient
from stockexpert.store import Store


class Place(World):
    """A pretend price service, and a folder that is connected to the database."""

    def __init__(self, folder, dsn, symbols=(), **more):
        super().__init__(folder, symbols, **more)
        self.store = Store(dsn)
        names = [{"Code": s, "Name": f"{s} Ltd", "Type": "Common Stock"} for s in symbols]
        (folder / "active.json").write_text(json.dumps(names))

    def turn(self, watch=(), since=None):
        http = httpx.Client(transport=httpx.MockTransport(self.reply))
        client = EodhdClient("KEY", http=http, wait=0, per_minute=10**6)
        self.asked = []
        return update(self.store, client, self.folder, lambda: self.now, watch, since)

    def rows(self, s):
        return json.loads((self.folder / f"eod-{s}.json").read_text())


def one(dsn, sql, *args):
    with psycopg.connect(dsn) as c:
        return c.execute(sql, args).fetchone()


def test_the_first_turn_fills_supabase(dsn, tmp_path):
    home = Place(tmp_path / "home", dsn, ["AAA", "BBB"])
    (tmp_path / "sectors.csv").write_text("symbol,sector\nAAA,Cement\n")
    assert home.turn()["changed"]
    assert one(dsn, "select count(*), max(date) from daily_prices") == (42, date(2026, 12, 29))
    assert one(dsn, "select name, sector, followed from securities where symbol = 'AAA'") == (
        "AAA Ltd", "Cement", "index",
    )  # fmt: skip
    assert one(dsn, "select state->'used'->>'n' from price_updates") == ("2",)


def test_an_empty_folder_continues_where_the_other_one_stopped(dsn, tmp_path):
    home = Place(tmp_path / "home", dsn, ["AAA", "BBB"])
    home.turn()
    cloud = Place(tmp_path / "cloud", dsn)
    cloud.turn()
    assert cloud.asked == []  # nothing is asked twice
    assert cloud.rows("AAA") == home.rows("AAA")
    cloud.now, cloud.published = at("2026-12-30 19:35"), date(2026, 12, 30)
    cloud.turn(since=date(2026, 12, 20))
    assert len(cloud.asked) == 2
    home.now = at("2026-12-30 20:00")
    home.turn()
    assert home.asked == []
    assert home.last("AAA") == "2026-12-30"
    assert len(home.rows("AAA")) == 22  # the older days are still here


def test_both_places_share_the_free_requests(dsn, tmp_path):
    names = [f"S{i:02d}" for i in range(30)]
    home, cloud = Place(tmp_path / "home", dsn, names), Place(tmp_path / "cloud", dsn)
    home.turn()
    cloud.turn()
    assert (len(home.asked), len(cloud.asked)) == (20, 0)
    cloud.now = at("2026-12-30 07:30")  # a new day for the price service
    cloud.turn()
    assert {s for _, s in cloud.asked} == set(names) - {s for _, s in home.asked}


def test_only_one_place_updates_at_a_time(dsn, tmp_path):
    home, cloud = Place(tmp_path / "home", dsn, ["AAA"]), Place(tmp_path / "cloud", dsn)
    asked, go = threading.Event(), threading.Event()
    answer = home.reply

    def slow(request):
        asked.set()
        assert go.wait(20)
        return answer(request)

    home.reply = slow
    first = threading.Thread(target=home.turn)
    first.start()
    assert asked.wait(20)
    try:
        assert cloud.turn() is None
    finally:
        go.set()
        first.join()
    assert cloud.turn() is not None


def test_shares_that_people_own_come_first(dsn, tmp_path):
    with psycopg.connect(dsn) as c:
        c.execute("insert into invited_emails values ('a@example.com') on conflict do nothing")
        person = c.execute(
            "insert into auth.users (email) values ('a@example.com') returning id"
        ).fetchone()[0]
        c.execute(
            "update profiles set shares = %s, buying_plan = %s where id = %s",
            (Jsonb([{"sym": "S28", "q": 5}]), Jsonb({"budget": 1, "s": ["S29"]}), person),
        )
    try:
        home = Place(tmp_path / "home", dsn, [f"S{i:02d}" for i in range(30)])
        home.turn(watch=["S27"])
        assert {s for _, s in home.asked[:3]} == {"S27", "S28", "S29"}
    finally:
        with psycopg.connect(dsn) as c:
            c.execute("delete from auth.users where id = %s", (person,))


def test_a_corrected_price_and_dividends_reach_the_other_place(dsn, tmp_path):
    home, cloud = Place(tmp_path / "home", dsn, ["AAA"]), Place(tmp_path / "cloud", dsn)
    home.turn()
    cloud.turn()
    paid = [{"date": "2026-12-30", "value": 3, "unadjustedValue": 3}]
    answer = cloud.reply

    def reply(request):
        if "/div/" in request.url.path:
            return httpx.Response(200, json=paid)
        return answer(request)

    cloud.reply = reply
    cloud.now, cloud.published = at("2026-12-30 19:35"), date(2026, 12, 30)
    cloud.close = {("AAA", date(2026, 12, 29)): 101.0, ("AAA", date(2026, 12, 30)): 97.0}
    cloud.turn()
    home.now = at("2026-12-30 20:00")
    home.turn()
    assert [r["close"] for r in home.rows("AAA")[-2:]] == [101, 97]
    assert json.loads((home.folder / "div-AAA.json").read_text()) == paid


def test_a_share_outside_the_index_stays_in_its_own_folder(dsn, tmp_path):
    home = Place(tmp_path / "home", dsn, ["AAA", "ZZZ"])
    (home.folder / "own").mkdir()
    for kind in ("eod", "div", "splits"):
        (home.folder / f"{kind}-ZZZ.json").rename(home.folder / "own" / f"{kind}-ZZZ.json")
    home.turn()
    cloud = Place(tmp_path / "cloud", dsn)
    cloud.turn()
    assert (cloud.folder / "own/eod-ZZZ.json").exists()
    assert not (cloud.folder / "eod-ZZZ.json").exists()


def test_work_done_without_supabase_is_sent_later(dsn, tmp_path):
    home = Place(tmp_path / "home", dsn, ["AAA"])
    home.turn()
    home.now, home.published = at("2026-12-30 19:35"), date(2026, 12, 30)
    home.run()  # the database could not be reached
    home.turn()
    assert one(dsn, "select max(date) from daily_prices") == (date(2026, 12, 30),)


def test_a_failed_download_is_still_counted(dsn, tmp_path):
    home = Place(tmp_path / "home", dsn, ["AAA"])
    home.status = 402
    assert home.turn()["problem"]
    assert int(one(dsn, "select state->'used'->>'n' from price_updates")[0]) >= 1


@pytest.mark.parametrize("swap", [False, True])
def test_states_are_joined_with_the_newest_of_each(swap):
    a = {
        "fetched": {"A": "2026-12-28T15:00:00+00:00", "B": "2026-12-28T15:00:00+00:00"},
        "events": {}, "used": {"day": "2026-12-28", "n": 4},
        "ran": "2026-12-28T15:00:00+00:00", "problem": "old",
    }  # fmt: skip
    b = {
        "fetched": {"A": "2026-12-28T15:00:00.5+00:00"}, "events": {"A": "x"},
        "used": {"day": "2026-12-28", "n": 9},
        "ran": "2026-12-28T16:00:00+00:00", "problem": "",
    }  # fmt: skip
    b["events"]["A"] = "2026-12-01T00:00:00+00:00"
    out = merge_states(b, a) if swap else merge_states(a, b)
    assert out["fetched"] == {"A": b["fetched"]["A"], "B": a["fetched"]["B"]}
    assert out["events"] == b["events"]
    assert (out["used"]["n"], out["problem"]) == (9, "")
    assert merge_states(out, {"used": {"day": "2026-12-29", "n": 1}})["used"]["n"] == 1


def test_an_unusable_price_does_not_stop_the_others(dsn, tmp_path):
    home = Place(tmp_path / "home", dsn, ["AAA"])
    rows = [bar("2026-12-22", low=0), *home.rows("AAA")[-1:]]
    (home.folder / "eod-AAA.json").write_text(json.dumps(rows))
    home.turn()
    assert one(dsn, "select count(*) from daily_prices where date = '2026-12-22' and low <= 0") == (
        0,
    )
    assert one(dsn, "select count(*) from daily_prices")[0] > 0


def test_an_empty_computer_gets_the_lists_that_the_pages_need(dsn, tmp_path):
    home = Place(tmp_path / "home/eodhd", dsn, ["AAA", "BBB"])
    (tmp_path / "home/sectors.csv").write_text('symbol,sector\nAAA,"Leather, Shoes"\n')
    (tmp_path / "home/shariah.json").write_text('{"rows": {"AAA": {"s": "yes"}}}')
    home.turn()
    cloud = Place(tmp_path / "cloud/eodhd", dsn)
    (cloud.folder / "active.json").unlink()
    cloud.turn()
    data = tmp_path / "cloud"
    names = json.loads((data / "eodhd/active.json").read_text())
    assert names[0] == {"Code": "AAA", "Name": "AAA Ltd", "Type": "Common Stock"}
    text = (data / "sectors.csv").read_text()
    assert text.splitlines() == ["symbol,sector", 'AAA,"Leather, Shoes"']
    assert json.loads((data / "shariah.json").read_text())["rows"]["AAA"] == {"s": "yes"}


def test_the_website_sees_how_the_update_went_but_not_which_shares(dsn, tmp_path):
    Place(tmp_path / "home", dsn, ["AAA"]).turn()
    status = one(dsn, "select status from share_page")[0]
    assert set(status) == {"ran", "problem", "used"} and status["used"]["n"] == 1


def test_only_a_newer_page_replaces_the_page(dsn, tmp_path):
    store, page = Store(dsn), tmp_path / "preview.html"
    for text, made, shown in (("one", 1000, "one"), ("old", 500, "one"), ("two", 2000, "two")):
        page.write_text(text)
        os.utime(page, (made, made))
        publish(store, page)
        assert one(dsn, "select html from share_page") == (shown,)


def test_who_can_read_the_page_and_the_mail_files(dsn):
    with psycopg.connect(dsn) as c:
        c.execute("insert into share_page (html) values ('x')")
        ids = []
        for mail in ("a@example.com", "b@example.com"):
            c.execute("insert into invited_emails values (%s) on conflict do nothing", (mail,))
            sql = "insert into auth.users (email) values (%s) returning id"
            ids.append(c.execute(sql, (mail,)).fetchone()[0])
        for i in ids:
            c.execute("insert into mail_files values (%s, '{}')", (i,))
        c.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(ids[0]),))
        c.execute(
            "select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(ids[0])}),)
        )
        c.execute("set local role authenticated")
        assert c.execute("select html from share_page").fetchall() == [("x",)]
        assert c.execute("select id from mail_files").fetchall() == [(ids[0],)]
        for sql in ("update share_page set html = ''", "delete from mail_files"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(sql)
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute("insert into mail_files values (gen_random_uuid(), '{}')")
        c.execute("reset role")
        c.execute("set local role anon")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute("select html from share_page")
        c.rollback()
