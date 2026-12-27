"""The whole program, started from the command line, with a pretend price server."""

import json
import os
import subprocess
import sys
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pandas as pd
import psycopg
import pytest

from stockexpert.quality import trading_days
from stockexpert.sample import COLUMNS, make_bars

KEY = "TEST-KEY-1234"
BARS = make_bars(n_symbols=15, n_days=560)
DAYS = [d.date() for d in trading_days(BARS)]


@pytest.fixture
def server():
    """Answers like EODHD. `bars` can be changed by a test. S014 has left the market."""
    rows = {s: g.assign(date=g.date.dt.strftime("%Y-%m-%d")) for s, g in BARS.groupby("symbol")}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url, q = urlparse(self.path), parse_qs(urlparse(self.path).query)
            state["requests"].append(url.path)
            if q.get("api_token") != [KEY]:
                return self.reply(401, {"message": "bad key"})
            if state["broken"]:
                return self.reply(200, {"message": "maintenance"})
            if "exchange-symbol-list" in url.path:
                old = "delisted" in q
                names = ["S014"] if old else [f"S{i:03d}" for i in range(14)]
                return self.reply(
                    200, [{"Code": n, "Name": n, "Type": "Common Stock"} for n in names]
                )
            if "/splits/" in url.path or "/div/" in url.path:
                return self.reply(200, [])
            own = rows[url.path.split("/")[-1].removesuffix(".KAR")]
            own = own[(own.date >= q["from"][0]) & (own.date <= state["until"])]
            return self.reply(200, own[COLUMNS[1:]].to_dict("records"))

        def reply(self, status, data):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    state = {"until": "9999", "broken": False, "requests": []}
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{http.server_port}"
    yield state
    http.shutdown()
    http.server_close()


@pytest.fixture
def program(server, dsn, tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("SUPABASE")}
    env |= {"EODHD_API_KEY": KEY, "EODHD_BASE_URL": server["url"], "DATABASE_URL": dsn}

    def run(*args, **changes):
        settings = {k: v for k, v in (env | changes).items() if v is not None}
        done = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "stockexpert.cli", *map(str, args)],
            cwd=tmp_path, env=settings, capture_output=True, text=True, timeout=100,
        )  # fmt: skip
        output = done.stdout + done.stderr
        assert KEY not in output and "postgres" not in output.lower(), output
        return done.returncode, output

    return run


def query(dsn, sql):
    with psycopg.connect(dsn) as c:
        return c.execute(sql).fetchall()


def test_a_week_of_daily_runs(program, server, dsn):
    a, b = DAYS[-2], DAYS[-1]
    server["until"] = str(a)
    assert program("daily", "--today", a) == (0, "published\n")
    assert program("daily", "--today", a) == (0, "already_done\n")
    assert program("daily", "--today", a + timedelta(days=1))[1] == "no_new_day\n"
    server["until"] = "9999"
    assert program("daily", "--today", b) == (0, "published\n")

    assert query(dsn, "select count(*) from ranking_runs") == [(4,)]
    assert query(dsn, "select count(*) from picks") == [(40,)]
    assert query(dsn, "select status from job_runs order by id") == [
        ("published",), ("already_done",), ("no_new_day",), ("published",),
    ]  # fmt: skip
    # Yesterday's picks now have a buying price, and the plan bought what it said it would.
    assert query(dsn, "select count(*) from pick_results where entry_price is not null")[0][0] > 0
    unplanned = query(
        dsn,
        "select t.symbol from plan_actions t where t.kind = 'trade' and t.side = 'buy' and not "
        "exists (select 1 from plan_actions o where o.kind = 'order' and o.symbol = t.symbol "
        "and o.plan = t.plan and o.date < t.date)",
    )
    assert unplanned == []


def test_broken_provider_publishes_nothing(program, server, dsn):
    server["broken"] = True
    code, output = program("daily", "--today", DAYS[-1])
    assert code == 1 and "bad_data" in output
    assert query(dsn, "select count(*) from ranking_runs") == [(0,)]
    assert query(dsn, "select status from job_runs") == [("bad_data",)]


def test_missing_settings_are_explained(program):
    code, output = program("daily", EODHD_API_KEY=None)
    assert code == 1 and "EODHD_API_KEY is missing" in output and "Traceback" not in output


def test_unreachable_database_shows_no_address(program):
    code, output = program("daily", DATABASE_URL="postgresql://postgres:secret@127.0.0.1:1/x")
    assert code == 1 and "secret" not in output and "Traceback" not in output


def test_history_sectors_and_past_data_test(program, dsn, tmp_path):
    code, output = program("history", "--start", "2015-01-01")
    assert code == 0, output
    saved = pd.read_parquet(tmp_path / "data" / "history.parquet")
    assert saved.symbol.nunique() == 15 and len(saved) == len(BARS)

    (tmp_path / "data" / "sectors.csv").write_text("symbol,sector\nS001,Cement\nNOPE,Banks\n")
    code, output = program("sectors")
    assert code == 0 and "NOPE" in output
    assert query(dsn, "select sector from securities where symbol = 'S001'") == [("Cement",)]

    code, output = program("backtest", "--horizon", "1m")
    assert code == 0 and "Status: " in output and "all rules" in output
    assert query(dsn, "select final_exam from backtests") == [(False,)]

    assert program("backtest", "--horizon", "1m", "--final-exam")[0] == 0
    assert len(list((tmp_path / "docs" / "results").glob("*.json"))) == 1
    for extra in ([], ["--final-exam"]):
        code, output = program("backtest", "--horizon", "1m", *extra)
        assert code == 1 and "already" in output
    assert query(dsn, "select count(*) from backtests") == [(2,)]


def test_daily_run_from_files_needs_no_price_service(program, server, dsn, tmp_path):
    code, output = program("daily", "--files", "data/psx", "--today", DAYS[-1])
    assert code == 1 and "stockexpert history" in output
    server["until"] = str(DAYS[-2])
    assert program("history", "--start", "2015-01-01")[0] == 0
    server["broken"] = True
    folder = tmp_path / "data" / "psx"
    folder.mkdir()
    day = BARS[BARS.date.dt.date == DAYS[-1]].set_index("symbol")
    before = BARS[BARS.date.dt.date == DAYS[-2]].set_index("symbol").close
    (folder / "today.Z").write_text(
        "\n".join(
            f"{DAYS[-1]:%d%b%Y}|{s}|0804|{s}|{r.open}|{r.high}|{r.low}|{r.close}|{r.volume}"
            f"|{before[s]}|||"
            for s, r in day.iterrows()
        )
    )
    run = ("daily", "--files", "data/psx", "--today", DAYS[-1])
    assert program(*run, EODHD_API_KEY=None) == (0, "published\n")
    assert query(dsn, "select distinct sector from securities where active") == [("Cement",)]


def test_past_data_test_needs_history(program):
    code, output = program("backtest", "--horizon", "1m")
    assert code == 1 and "stockexpert history" in output and "Traceback" not in output


def test_the_cloud_price_job_never_names_a_share(program, dsn):
    code, output = program("prices")
    assert code == 1 and "no prices yet" in output
    with psycopg.connect(dsn) as c:
        c.execute(
            "insert into securities (symbol, name, type, active, followed) "
            "values ('S001', 'S001', 'Common Stock', true, 'index')"
        )
    code, output = program("prices", EODHD_API_KEY="WRONG-VALUE")
    assert code == 1 and "S001" not in output and "WRONG" not in output
    code, output = program("prices")
    assert code == 0 and "S001" not in output, output
    assert query(dsn, "select count(*) from daily_prices")[0][0] > 100


def test_the_finished_page_is_sent_to_the_website(program, dsn, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/preview.html").write_text("THE PAGE")
    assert program("publish")[0] == 0
    assert query(dsn, "select html from share_page") == [("THE PAGE",)]
