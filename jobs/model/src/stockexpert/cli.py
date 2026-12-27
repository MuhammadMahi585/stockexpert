"""The `stockexpert` program. Run it from the project's main folder."""

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd
import psycopg

from stockexpert import cloud, history
from stockexpert.backtest import EXAM_DAYS, Result, decide_status, run_backtest
from stockexpert.config import SETTINGS, VERSION
from stockexpert.daily import BadData, run_daily
from stockexpert.eodhd import BASE, DownloadError, EodhdClient
from stockexpert.plan import compare_rules
from stockexpert.psx import PsxFiles
from stockexpert.quality import trading_days
from stockexpert.store import Store

PAKISTAN = timezone(timedelta(hours=5))
OPENING = time(9, 15)
DATA = Path("data")
RESULTS = Path("docs/results")


class Stop(Exception):
    """Ends the program with a plain message."""


def _setting(name: str) -> str:
    if value := os.environ.get(name):
        return value
    raise Stop(f"{name} is missing. Add it to .env, or to the secrets on GitHub.")


def _client() -> EodhdClient:
    return EodhdClient(_setting("EODHD_API_KEY"), base=os.environ.get("EODHD_BASE_URL") or BASE)


def _store() -> Store:
    return Store(_setting("DATABASE_URL"))


def _sectors(file: Path) -> dict[str, str]:
    if not file.exists():
        return {}
    table = pd.read_csv(file, dtype=str, keep_default_na=False)
    if not {"symbol", "sector"} <= set(table.columns):
        raise Stop(f"{file} needs two columns: symbol, sector")
    return {s.strip(): x.strip() for s, x in zip(table.symbol, table.sector, strict=True) if x}


def _files(folder: Path) -> PsxFiles:
    history_file, shares_file = DATA / "history.parquet", DATA / "securities.parquet"
    if not (history_file.exists() and shares_file.exists()):
        raise Stop("There is no price history yet. Run: stockexpert history")
    return PsxFiles(folder, pd.read_parquet(history_file), pd.read_parquet(shares_file))


def daily(args) -> None:
    now = datetime.now(PAKISTAN)
    after_open = args.today is None and now.time() >= OPENING
    source = _files(args.files) if args.files else _client()
    outcome = run_daily(source, _store(), args.today or now.date(), VERSION, after_open)
    print(outcome)
    if outcome == "bad_data":
        raise Stop("Nothing was published. The reason is saved in the job_runs table.")


def prices(args) -> None:
    """The free plan's daily update. Its output never names a share: it could be somebody's own."""
    store = _store()
    if not store.followed():
        raise Stop("Supabase has no prices yet. Run tools/update-prices.py on your computer first.")
    recent = datetime.now(PAKISTAN).date() - timedelta(days=400)
    done = cloud.update(
        store, _client(), args.data / "eodhd", lambda: datetime.now(UTC), since=recent
    )
    if done is None:
        print("The website is updating prices right now, so there is nothing to do.")
        return
    print(f"{'New' if done['changed'] else 'No new'} prices.", end=" ")
    print(f"{done['asked'].get('n', 0)} of 20 free requests used today.")
    if done["problem"]:
        raise Stop("EODHD did not answer as expected. The System page shows the reason.")


def publish(args) -> None:
    cloud.publish(_store(), args.data / "preview.html")
    print("The share pages were sent to the website.")


def full_history(args) -> None:
    bars, listed, warnings = history.fetch(_client(), args.start)
    DATA.mkdir(exist_ok=True)
    file = DATA / "history.parquet"
    bars.to_parquet(file, compression="zstd", index=False)
    listed.to_parquet(DATA / "securities.parquet", index=False)
    gone = (~listed.active).sum()
    print(f"{bars.symbol.nunique()} shares, {len(bars)} prices, {gone} shares left the market")
    print(*warnings, sep="\n")
    if os.environ.get("DATABASE_URL"):
        store = _store()
        store.save_securities(listed)
        store.save_prices(bars)
    if os.environ.get("SUPABASE_URL"):
        history.upload(file, _setting("SUPABASE_URL"), _setting("SUPABASE_SERVICE_KEY"))


def sectors(args) -> None:
    known = _sectors(args.file)
    if not known:
        raise Stop(f"No sectors found in {args.file}")
    unknown = _store().set_sectors(known)
    print(f"{len(known) - len(unknown)} sectors saved")
    if unknown:
        print(f"Not in the share list: {', '.join(unknown)}")


def backtest(args) -> None:
    exam_file = RESULTS / f"{VERSION}-{args.horizon}-final-exam.json"
    if exam_file.exists():
        raise Stop(f"{VERSION} already had its final exam: {exam_file}. Change VERSION first.")
    if not (DATA / "history.parquet").exists():
        raise Stop("There is no price history yet. Run: stockexpert history")
    bars = pd.read_parquet(DATA / "history.parquet")
    securities = pd.read_parquet(DATA / "securities.parquet")
    known = _sectors(DATA / "sectors.csv")
    securities["sector"] = securities.symbol.map(known)
    if securities.sector.isna().all():
        print("Warning: data/sectors.csv is missing, so the long plan can hold only 2 shares.")
    days = trading_days(bars)
    if len(days) < SETTINGS.min_history[args.horizon] + EXAM_DAYS + 1:
        raise Stop("There is not enough price history for this test.")

    main_test = run_backtest(bars, securities, args.horizon)
    before_exam = days[-EXAM_DAYS - 1]
    plan = "short" if args.horizon == "1m" else "long"
    past = bars[bars.date <= before_exam]
    plans = compare_rules(past, securities, plan)
    wins = bool(plans.total_return[0] > plans.average_share[0])
    exam = (
        run_backtest(bars, securities, args.horizon, final_exam=True) if args.final_exam else None
    )
    status = decide_status(args.horizon, main_test, exam, wins)

    _show("Test on past years", main_test)
    if exam:
        _show("Final exam", exam)
    print(f"\nThe {plan}-term plan\n{plans.round(3).to_string(index=False)}\n\nStatus: {status}")
    if os.environ.get("DATABASE_URL"):
        store = _store()
        store.save_backtest(VERSION, exam or main_test, status, plans, exam=bool(exam))
    if exam:
        RESULTS.mkdir(parents=True, exist_ok=True)
        with exam_file.open("x", encoding="utf8") as f:
            json.dump({"status": status, "test": _plain(main_test), "exam": _plain(exam)}, f)


def _show(title: str, r: Result) -> None:
    print(f"\n{title}: {len(r.periods)} lists")
    print(f"  Our list      {r.total_return:8.1%}")
    print(f"  Average share {r.average_stock_return:8.1%}")
    print(f"  Simple trend  {r.momentum_return:8.1%}")
    print(f"  Better than {r.random_wins} of 100 random lists")
    print(f"  Ahead of the average share with double costs: {r.double_cost_excess:.1%}")


def _plain(r: Result) -> dict:
    data = asdict(r)
    data.pop("periods")
    data["by_year"] = data["by_year"].to_dict("records")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(prog="stockexpert")
    commands = parser.add_subparsers(required=True)
    c = commands.add_parser("daily", help="download today's prices and publish the lists")
    c.add_argument("--today", type=date.fromisoformat, help="YYYY-MM-DD, for tests")
    c.add_argument("--files", type=Path, help="folder with closing files instead of EODHD")
    c.set_defaults(run=daily)
    c = commands.add_parser("prices", help="collect closing prices with the free plan")
    c.add_argument("--data", type=Path, default=Path("data"))
    c.set_defaults(run=prices)
    c = commands.add_parser("publish", help="send the finished share pages to the website")
    c.add_argument("--data", type=Path, default=Path("data"))
    c.set_defaults(run=publish)
    c = commands.add_parser("history", help="download the full price history")
    c.add_argument("--start", type=date.fromisoformat, default=date(2000, 1, 1))
    c.set_defaults(run=full_history)
    c = commands.add_parser("sectors", help="save each share's sector from a CSV file")
    c.add_argument("file", type=Path, nargs="?", default=DATA / "sectors.csv")
    c.set_defaults(run=sectors)
    c = commands.add_parser("backtest", help="test the lists and plans on past data")
    c.add_argument("--horizon", choices=["1m", "12m"], required=True)
    c.add_argument("--final-exam", action="store_true", help="allowed once for each version")
    c.set_defaults(run=backtest)
    args = parser.parse_args()
    try:
        args.run(args)
    except (Stop, BadData, DownloadError, RuntimeError) as error:
        sys.exit(str(error))
    except (psycopg.Error, httpx.HTTPError) as error:
        # These messages can hold addresses or keys, so only the type is shown.
        sys.exit(f"Could not finish: {type(error).__name__}")


if __name__ == "__main__":
    main()
