"""The only file that contacts the database."""

import json
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime

import pandas as pd
import psycopg
from psycopg.types.json import Jsonb

from stockexpert.backtest import Result, Status
from stockexpert.config import HORIZON_DAYS, SETTINGS, Horizon
from stockexpert.market import MarketSignal
from stockexpert.plan import PlanState
from stockexpert.ranking import top_picks
from stockexpert.sample import COLUMNS

YEARS_KEPT = 5
LOCK = 20261228  # any fixed number: whoever holds it may update prices
RANK_COLUMNS = ["symbol", "rank", "score", "risk", "reasons", "caution"]
RESULT_COLUMNS = [
    "run_id", "symbol", "status", "entry_date", "entry_price", "exit_date", "exit_price",
    "net_return", "benchmark_return",
]  # fmt: skip


@dataclass(frozen=True)
class Day:
    """Everything one trading day publishes. It is saved completely or not at all."""

    as_of: date
    lists: Mapping[Horizon, pd.DataFrame]
    signal: MarketSignal | None
    plans: Mapping[str, tuple[PlanState, list[dict]]]
    late: bool = False  # published after the opening it was meant for


def _rows(frame: pd.DataFrame) -> list[tuple]:
    """Rows with None in place of empty values."""
    return list(frame.astype(object).where(frame.notna(), None).itertuples(index=False, name=None))


class Store:
    def __init__(self, dsn: str):
        self._dsn = dsn

    def _connect(self) -> psycopg.Connection:
        # Supabase's shared connections do not support prepared statements.
        return psycopg.connect(self._dsn, prepare_threshold=None)

    def _frame(self, sql: str, args: tuple = ()) -> pd.DataFrame:
        with self._connect() as c:
            cursor = c.execute(sql, args)
            return pd.DataFrame(cursor.fetchall(), columns=[d.name for d in cursor.description])

    def _value(self, sql: str, args: tuple = ()):
        with self._connect() as c:
            row = c.execute(sql, args).fetchone()
        return row[0] if row else None

    # ---- shares and prices
    def save_securities(self, securities: pd.DataFrame) -> None:
        """Replaces the list. Shares that are gone become inactive; known sectors stay."""
        if "sector" not in securities:
            securities = securities.assign(sector=None)
        rows = _rows(securities[["symbol", "name", "type", "active", "sector"]])
        with self._connect() as c, c.cursor() as cur:
            cur.execute("update securities set active = false where active")
            cur.executemany(
                "insert into securities (symbol, name, type, active, sector) "
                "values (%s, %s, %s, %s, %s) on conflict (symbol) do update set "
                "name = excluded.name, type = excluded.type, active = excluded.active, "
                "sector = coalesce(excluded.sector, securities.sector)",
                rows,
            )

    def securities(self) -> pd.DataFrame:
        return self._frame("select symbol, name, type, active, sector from securities order by 1")

    def set_sectors(self, sectors: Mapping[str, str]) -> list[str]:
        """Saves sectors and returns the symbols that are not in the share list."""
        unknown = []
        with self._connect() as c:
            for symbol, sector in sectors.items():
                done = c.execute(
                    "update securities set sector = %s where symbol = %s", (sector, symbol)
                )
                if not done.rowcount:
                    unknown.append(symbol)
        return unknown

    @staticmethod
    def _put_prices(c: psycopg.Connection, rows: Iterable[tuple]) -> None:
        """Adds rows in the order of COLUMNS. A known day gets the newest values."""
        names = ", ".join(COLUMNS)
        values = ", ".join(COLUMNS[2:])
        fresh = ", ".join(f"excluded.{c}" for c in COLUMNS[2:])
        old = ", ".join(f"daily_prices.{c}" for c in COLUMNS[2:])
        c.execute("create temp table fresh (like daily_prices including defaults) on commit drop")
        with c.cursor().copy(f"copy fresh ({names}) from stdin") as copy:
            for row in rows:
                copy.write_row(row)
        c.execute(
            f"insert into daily_prices ({names}) select {names} from fresh "  # noqa: S608
            f"on conflict (symbol, date) do update set ({values}) = ({fresh}) "
            f"where ({old}) is distinct from ({fresh})"
        )

    def save_prices(self, bars: pd.DataFrame) -> None:
        oldest = bars.date.max() - pd.DateOffset(years=YEARS_KEPT)
        recent = bars.loc[bars.date >= oldest, COLUMNS].itertuples(index=False)
        with self._connect() as c:
            self._put_prices(c, ((row.symbol, row.date.date(), *row[2:]) for row in recent))
            c.execute("delete from daily_prices where date < %s", (oldest.date(),))

    # ---- prices of the free plan, see cloud.py
    @contextmanager
    def only_one(self) -> Iterator[bool]:
        """True while nobody else updates prices. A lost connection frees the place by itself."""
        with psycopg.connect(self._dsn, prepare_threshold=None, autocommit=True) as c:
            yield c.execute("select pg_try_advisory_lock(%s)", (LOCK,)).fetchone()[0]

    def price_state(self) -> dict:
        return self._value("select state from price_updates") or {}

    def followed(self) -> dict[str, str]:
        sql = "select symbol, followed from securities where followed is not null order by 1"
        with self._connect() as c:
            return dict(c.execute(sql).fetchall())

    def owned(self) -> list[str]:
        """The shares in everybody's portfolio and buying plan."""
        with self._connect() as c:
            return [
                symbol
                for (symbol,) in c.execute(
                    "select distinct x->>'sym' from profiles, jsonb_array_elements(shares) x "
                    "where x->>'sym' is not null union "
                    "select jsonb_array_elements_text(buying_plan->'s') from profiles "
                    "where jsonb_typeof(buying_plan->'s') = 'array'"
                )
            ]

    def prices(self, symbols: list[str], since: date | None = None) -> dict[str, list[dict]]:
        """Rows like the ones that EODHD sends."""
        out = defaultdict(list)
        if symbols:
            sql = (
                f"select {', '.join(COLUMNS)} from daily_prices "  # noqa: S608
                "where symbol = any(%s) and date >= %s order by symbol, date"
            )
            with self._connect() as c:
                for symbol, day, *rest in c.execute(sql, (symbols, since or date.min)):
                    out[symbol].append(
                        {"date": str(day)} | dict(zip(COLUMNS[2:], rest, strict=True))
                    )
        return out

    def events(self, symbols: list[str]) -> dict[tuple[str, str], list[dict]]:
        out = defaultdict(list)
        if symbols:
            sql = (
                "select symbol, kind, details from price_events "
                "where symbol = any(%s) order by date"
            )
            with self._connect() as c:
                for symbol, kind, details in c.execute(sql, (symbols,)):
                    out[symbol, kind].append(details)
        return out

    def save_collected(
        self,
        shares: list[tuple],
        prices: Mapping[str, list[dict]],
        events: Mapping[tuple[str, str], list[dict]],
        state: dict,
        shariah: dict | None = None,
    ) -> None:
        """Everything of one turn, or nothing. `shares`: symbol, name, type, sector, followed."""
        rows = (
            (symbol, r["date"], *(r[k] for k in COLUMNS[2:]))
            for symbol, saved in prices.items()
            for r in saved
            # The table refuses a price of 0, and one bad day must not stop the others.
            if all(r[k] and r[k] > 0 for k in COLUMNS[2:7])
        )
        with self._connect() as c, c.cursor() as cur:
            cur.executemany(
                "insert into securities (symbol, name, type, active, sector, followed) "
                "values (%s, %s, %s, true, %s, %s) on conflict (symbol) do update set "
                "sector = coalesce(securities.sector, excluded.sector), "
                "followed = excluded.followed",
                shares,
            )
            self._put_prices(c, rows)
            cur.executemany(
                "insert into price_events (symbol, kind, date, details) values (%s, %s, %s, %s) "
                "on conflict (symbol, kind, date) do update set details = excluded.details",
                [
                    (symbol, kind, r["date"], Jsonb(r))
                    for (symbol, kind), saved in events.items()
                    for r in saved
                ],
            )
            cur.execute(
                "insert into price_updates (state, shariah) values (%s, %s) on conflict (only_row) "
                "do update set state = excluded.state, updated_at = now(), "
                "shariah = coalesce(excluded.shariah, price_updates.shariah)",
                (Jsonb(state), Jsonb(shariah) if shariah else None),
            )
            # The website shows how the update went. It never needs to know which shares were asked.
            status = {k: state[k] for k in ("ran", "problem", "used") if k in state}
            cur.execute(
                "insert into share_page (status) values (%s) "
                "on conflict (only_row) do update set status = excluded.status",
                (Jsonb(status),),
            )

    def lists(self) -> tuple[list[tuple], dict | None]:
        """Symbol, name, type and sector of the collected shares, and the Shariah list."""
        sql = (
            "select symbol, name, type, sector from securities "
            "where followed is not null order by 1"
        )
        with self._connect() as c:
            shares = c.execute(sql).fetchall()
            row = c.execute("select shariah from price_updates").fetchone()
        return shares, row and row[0]

    def save_page(self, html: str, made: datetime) -> None:
        with self._connect() as c:
            c.execute(
                "insert into share_page (html, built_at) values (%s, %s) on conflict (only_row) "
                "do update set html = excluded.html, built_at = excluded.built_at "
                "where share_page.built_at is null or share_page.built_at < excluded.built_at",
                (html, made),
            )

    # ---- publishing
    @staticmethod
    def _add_version(c: psycopg.Connection, version: str) -> None:
        for horizon in HORIZON_DAYS:
            c.execute(
                "insert into model_versions (version, horizon, settings) values (%s, %s, %s) "
                "on conflict do nothing",
                (version, horizon, Jsonb(asdict(SETTINGS))),
            )

    def publish(self, version: str, day: Day) -> bool:
        """False if this day already has lists for this version."""
        with self._connect() as c, c.cursor() as cur:
            self._add_version(c, version)
            for horizon, ranked in day.lists.items():
                run = cur.execute(
                    "insert into ranking_runs (as_of, horizon, model_version, late) "
                    "values (%s, %s, %s, %s) on conflict do nothing returning id",
                    (day.as_of, horizon, version, day.late),
                ).fetchone()
                if run is None:
                    c.rollback()
                    return False
                cur.executemany(
                    "insert into rankings "
                    "(run_id, symbol, rank, score, risk, reasons, caution, signals) "
                    "values (%s, %s, %s, %s, %s, %s, %s, %s)",
                    [
                        (run[0], *(r[c] for c in RANK_COLUMNS), Jsonb(r["signals"]))
                        for r in ranked.to_dict("records")
                    ],
                )
                cur.executemany(
                    "insert into picks (run_id, symbol, rank) values (%s, %s, %s)",
                    [
                        (run[0], r["symbol"], r["rank"])
                        for r in top_picks(ranked).to_dict("records")
                    ],
                )
            if day.signal:
                cur.execute(
                    "insert into market_signals (as_of, model_version, level, good, checks) "
                    "values (%s, %s, %s, %s, %s)",
                    (
                        day.as_of,
                        version,
                        day.signal.level,
                        day.signal.good,
                        Jsonb(day.signal.checks),
                    ),
                )
            for plan, (state, trades) in day.plans.items():
                self._save_plan(cur, version, plan, day.as_of, state, trades)
        return True

    @staticmethod
    def _save_plan(cur, version, plan, as_of, state: PlanState, trades: list[dict]) -> None:
        cur.execute(
            "insert into plan_states (model_version, plan, as_of, state) values (%s, %s, %s, %s) "
            "on conflict (model_version, plan) do update "
            "set as_of = excluded.as_of, state = excluded.state",
            (version, plan, as_of, Jsonb(json.loads(state.to_json()))),
        )
        rows = [
            (t["date"], "trade", t["side"], t["symbol"], t["reason"], None, None, None,
             t["price"], t["units"], t["net_return"], None)
            for t in trades
        ] + [
            (as_of, "order", o.side, o.symbol, o.reason, o.amount, o.limit, o.stop,
             None, None, None, o.at)
            for o in state.orders
        ]  # fmt: skip
        cur.executemany(
            "insert into plan_actions (model_version, plan, date, kind, side, symbol, reason, "
            "amount, price_limit, stop, price, units, net_return, at) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [(version, plan, *row) for row in rows],
        )

    def last_published(self, version: str) -> date | None:
        return self._value(
            "select max(as_of) from ranking_runs where model_version = %s", (version,)
        )

    def plan_state(self, version: str, plan: str) -> PlanState:
        """The saved plan, or a new one."""
        saved = self._value(
            "select state from plan_states where model_version = %s and plan = %s", (version, plan)
        )
        return PlanState.from_json(json.dumps(saved)) if saved else PlanState()

    # ---- results of past picks
    def open_picks(self) -> pd.DataFrame:
        return self._frame(
            "select p.run_id, r.as_of, r.horizon, p.symbol from picks p "
            "join ranking_runs r on r.id = p.run_id "
            "left join pick_results x on x.run_id = p.run_id and x.symbol = p.symbol "
            "where x.status is null or x.status = 'open' order by r.as_of, p.run_id, p.rank"
        )

    def run_symbols(self, run_ids: list[int]) -> dict[int, list[str]]:
        """Every share that was ranked in each run."""
        sql = "select run_id, symbol from rankings where run_id = any(%s) order by run_id, symbol"
        ranked = self._frame(sql, ([int(r) for r in run_ids],))
        return ranked.groupby("run_id").symbol.agg(list).to_dict()

    def save_results(self, results: pd.DataFrame) -> None:
        names = ", ".join(RESULT_COLUMNS)
        changes = ", ".join(f"{c} = excluded.{c}" for c in RESULT_COLUMNS[2:])
        places = ", ".join(["%s"] * len(RESULT_COLUMNS))
        with self._connect() as c, c.cursor() as cur:
            cur.executemany(
                f"insert into pick_results ({names}) values ({places}) "  # noqa: S608
                f"on conflict (run_id, symbol) do update set {changes}, updated_at = now() "
                # A share that was bought can never become "not bought" later.
                "where not (excluded.status = 'not_bought' "
                "and pick_results.entry_price is not null)",
                _rows(results[RESULT_COLUMNS]),
            )

    # ---- past-data tests and jobs
    def save_backtest(
        self, version: str, result: Result, status: Status, plans: pd.DataFrame, exam: bool
    ) -> None:
        summary = asdict(result)
        periods = json.loads(summary.pop("periods").to_json(orient="records", date_format="iso"))
        summary["by_year"] = summary["by_year"].to_dict("records")
        summary["plans"] = plans.to_dict("records")
        with self._connect() as c:
            self._add_version(c, version)
            c.execute(
                "insert into backtests "
                "(model_version, horizon, final_exam, status, summary, periods) "
                "values (%s, %s, %s, %s, %s, %s)",
                (version, result.horizon, exam, status, Jsonb(summary), Jsonb(periods)),
            )
            c.execute(
                "update model_versions set status = %s where version = %s and horizon = %s",
                (status, version, result.horizon),
            )

    def start_job(self, as_of: date) -> int:
        return self._value("insert into job_runs (as_of) values (%s) returning id", (as_of,))

    def finish_job(
        self, job_id: int, status: str, problems: list[str], stock_count: int | None = None
    ) -> None:
        with self._connect() as c:
            c.execute(
                "update job_runs set finished_at = now(), status = %s, problems = %s, "
                "stock_count = %s where id = %s",
                (status, problems, stock_count, job_id),
            )

    def last_stock_count(self) -> int | None:
        return self._value(
            "select stock_count from job_runs where status = 'published' order by id desc limit 1"
        )
