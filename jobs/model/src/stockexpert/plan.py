"""The short-term and long-term plans.

One engine runs both the past-data test and the daily plan, so what is shown is what was tested.
Prices are adjusted prices. Money is a fraction: the plan starts with 1.0.
"""

import json
from dataclasses import asdict, dataclass, field, replace
from typing import Literal

import pandas as pd

from stockexpert.config import SETTINGS, Horizon
from stockexpert.market import MarketSignal, market_signal
from stockexpert.quality import trading_days
from stockexpert.ranking import daily_moves, rank_stocks
from stockexpert.trading import SILENT_DAYS, locked_days, net_return


@dataclass(frozen=True)
class PlanRules:
    name: Literal["short", "long"]
    horizon: Horizon
    hold_days: int
    slots: int = 10
    max_weight: float = 0.10
    max_gap: float = 0.02  # skip a share that opens this far above its last close
    use_stop: bool = False
    risk_per_share: float = 0.01  # part of the plan lost if the stop is reached
    cooling_days: int = 20
    use_signal: bool = False
    trail: float | None = None
    parts: int = 1
    part_days: int = 20
    review_days: int | None = None
    fill_days: int = 5  # after a review, days in which skipped shares may still be bought
    keep_rank: int | None = None
    per_sector: int | None = None


SHORT = PlanRules("short", "1m", 20, use_stop=True, use_signal=True)
LONG = PlanRules(
    "long", "12m", 756, trail=0.25, parts=3, review_days=63, keep_rank=30, per_sector=2
)
PLANS = {"short": SHORT, "long": LONG}
STOP_MULTIPLE, STOP_MIN, STOP_MAX = 3.0, 0.04, 0.12
SIGNAL_SIZE = {"invest": 1.0, "slow": 0.5, "wait": 0.0}
DUST = 1e-6


@dataclass(frozen=True)
class Order:
    symbol: str
    side: Literal["buy", "sell"]
    reason: str
    amount: float = 0.0  # fraction of the plan's value
    limit: float = 0.0  # highest opening price to pay
    stop: float | None = None
    close: float = 0.0  # price when the order was made
    price_date: str = ""  # the day of that price
    at: Literal["open", "close"] = "open"


@dataclass(frozen=True)
class Position:
    symbol: str
    units: float
    entry_price: float
    entry_date: str
    stop: float | None  # fraction below the entry price
    high: float
    price: float  # last known price
    days_held: int
    parts: int
    weight: float
    silent: int = 0
    price_date: str = ""  # the day of `price`


@dataclass(frozen=True)
class PlanState:
    cash: float = 1.0
    positions: dict[str, Position] = field(default_factory=dict)
    cooling: dict[str, int] = field(default_factory=dict)
    days: int = 0
    last_date: pd.Timestamp | None = None
    orders: list[Order] = field(default_factory=list)
    resting: int = 0  # places kept empty until the next review, after a safety exit

    @property
    def value(self) -> float:
        return self.cash + sum(p.units * p.price for p in self.positions.values())

    def to_json(self) -> str:
        data = asdict(self)
        data["last_date"] = self.last_date and self.last_date.date().isoformat()
        return json.dumps(data, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "PlanState":
        d = json.loads(text)
        d["positions"] = {s: Position(**p) for s, p in d["positions"].items()}
        d["orders"] = [Order(**o) for o in d["orders"]]
        d["last_date"] = d["last_date"] and pd.Timestamp(d["last_date"])
        return cls(**d)


class Market:
    """Prices by day, with rankings and signals remembered so versions can share them."""

    def __init__(self, bars: pd.DataFrame, securities: pd.DataFrame):
        self.bars = bars.sort_values(["symbol", "date"], ignore_index=True)
        self.securities = securities
        self.days = trading_days(bars)
        self._by_date = self.bars.sort_values(["date", "symbol"], ignore_index=True)
        self._ranked: dict = {}
        self._signals: dict = {}
        ratio = self.bars.adjusted_close / self.bars.close
        rows = self.bars[["symbol", "date", "volume"]].assign(
            open=self.bars.open * ratio, high=self.bars.high * ratio,
            low=self.bars.low * ratio, close=self.bars.adjusted_close,
        )  # fmt: skip
        locks = locked_days(self.bars)
        rows[["open_up", "open_down", "close_down"]] = locks[["open_up", "open_down", "close_down"]]
        self._rows = {d: g.set_index("symbol") for d, g in rows.groupby("date")}

    def prices(self, day: pd.Timestamp) -> pd.DataFrame:
        return self._rows[day]

    def price(self, symbol: str, day: pd.Timestamp) -> float | None:
        rows = self._rows.get(day)
        return float(rows.close[symbol]) if rows is not None and symbol in rows.index else None

    def window(self, day: pd.Timestamp) -> pd.DataFrame:
        """The last 430 days up to `day`: enough for every signal, and much faster to search."""
        dates = self._by_date.date
        first = dates.searchsorted(day - pd.Timedelta(days=430), side="right")
        return self._by_date.iloc[first : dates.searchsorted(day, side="right")]

    def ranked(self, day: pd.Timestamp, horizon: Horizon) -> pd.DataFrame:
        if (day, horizon) not in self._ranked:
            self._ranked[day, horizon] = rank_stocks(
                self.window(day), self.securities, day, horizon
            )
        return self._ranked[day, horizon]

    def signal(self, day: pd.Timestamp) -> MarketSignal | None:
        if day not in self._signals:
            self._signals[day] = market_signal(self.window(day), day, self.securities)
        return self._signals[day]


def stop_fraction(bars: pd.DataFrame, as_of: pd.Timestamp, symbols: list[str]) -> pd.Series:
    """How far below the buying price the stop is: wider for shares that move more."""
    past = bars[bars.symbol.isin(symbols) & (bars.date <= as_of)]
    past = past[past.date > as_of - pd.Timedelta(days=430)]
    return (STOP_MULTIPLE * daily_moves(past, as_of, symbols)).clip(STOP_MIN, STOP_MAX)


def decide(state: PlanState, market: Market, day: pd.Timestamp, rules: PlanRules) -> list[Order]:
    """What to do at the next opening, decided after the close of `day`."""
    # A sale that could not be carried out is tried again.
    orders = [o for o in state.orders if o.side == "sell" and o.symbol in state.positions]
    since_review = state.days % rules.review_days if rules.review_days else 0
    review = rules.review_days and since_review == 0 and state.days > 0
    leaving = {o.symbol for o in orders}
    # Without any ranking there is no reason to sell.
    if review and state.positions and len(ranked := market.ranked(day, rules.horizon)):
        keep = set(ranked.symbol[: rules.keep_rank]) | leaving
        orders += [
            Order(
                s,
                "sell",
                f"No longer in the top {rules.keep_rank}",
                close=p.price,
                price_date=p.price_date,
            )
            for s, p in state.positions.items()
            if s not in keep
        ]
        leaving = {o.symbol for o in orders}
    staying = [p for s, p in state.positions.items() if s not in leaving]
    for p in staying:
        if p.days_held >= rules.hold_days - 1:
            text = f"Held for {rules.hold_days} trading days"
            orders.append(
                Order(p.symbol, "sell", text, close=p.price, price_date=p.price_date, at="close")
            )
        if p.parts < rules.parts and p.days_held >= rules.part_days * p.parts:
            text = f"Part {p.parts + 1} of {rules.parts}"
            limit = p.price * (1 + rules.max_gap)
            orders.append(
                Order(
                    p.symbol,
                    "buy",
                    text,
                    p.weight / rules.parts,
                    limit,
                    p.stop,
                    p.price,
                    p.price_date,
                )
            )

    size = 1.0
    if rules.use_signal and (signal := market.signal(day)):
        size = SIGNAL_SIZE[signal.level]
    free = rules.slots - len(staying) - state.resting
    filling = not rules.review_days or since_review < rules.fill_days
    if free <= 0 or not filling or size == 0:
        return orders

    ranked = market.ranked(day, rules.horizon).symbol
    sector = market.securities.set_index("symbol").sector.fillna("Unknown")
    used = pd.Series([sector.get(p.symbol, "Unknown") for p in staying]).value_counts().to_dict()
    chosen: list[str] = []
    for s in ranked:
        if len(chosen) == free:
            break
        if s in state.positions or s in state.cooling:
            continue
        if rules.per_sector and used.get(sector[s], 0) >= rules.per_sector:
            continue
        used[sector[s]] = used.get(sector[s], 0) + 1
        chosen.append(s)
    if not chosen:
        return orders
    stops = stop_fraction(market.window(day), day, chosen) if rules.use_stop else None
    close = market.prices(day).close
    for s in chosen:
        stop = float(stops[s]) if stops is not None else None
        weight = min(rules.max_weight, rules.risk_per_share / stop) if stop else rules.max_weight
        price = float(close[s])
        orders.append(
            Order(
                s, "buy", "New share", weight * size / rules.parts,
                price * (1 + rules.max_gap), stop, price, day.date().isoformat(),
            )
        )  # fmt: skip
    return orders


def advance(
    state: PlanState,
    market: Market,
    day: pd.Timestamp,
    rules: PlanRules,
    cost: float = SETTINGS.cost_per_side,
) -> tuple[PlanState, list[dict]]:
    """Carry out the orders, stops and time limits of one trading day."""
    rows = market.prices(day)
    value, cash = state.value, state.cash
    held = dict(state.positions)
    cooling = {s: n - 1 for s, n in state.cooling.items() if n > 1}
    trades: list[dict] = []
    resting = state.resting
    date = day.date().isoformat()

    def sell(p: Position, price: float, reason: str) -> None:
        nonlocal cash
        cash += p.units * price * (1 - cost)
        del held[p.symbol]
        trades.append(
            {
                "symbol": p.symbol, "side": "sell", "date": date, "price": price,
                "units": p.units, "reason": reason,
                "net_return": net_return(p.entry_price, price, cost),
            }
        )  # fmt: skip

    def trading(symbol: str) -> pd.Series | None:
        if symbol not in rows.index:
            return None
        row = rows.loc[symbol]
        return row if row.volume > 0 else None

    sales = [o for o in state.orders if o.side == "sell" and o.at == "open"]
    for o in sales:
        row = trading(o.symbol)
        if o.symbol in held and row is not None and not row.open_down:
            sell(held[o.symbol], float(row.open), o.reason)
    for o in state.orders:
        row = trading(o.symbol)
        if o.side != "buy" or row is None or row.open_up or row.open > o.limit * (1 + 1e-9):
            continue
        if o.symbol not in held and len(held) >= rules.slots:
            continue  # a sale was blocked, so there is no free place
        spend = min(o.amount * value, cash)
        if spend <= DUST:
            continue
        price = float(row.open)
        units = spend / (price * (1 + cost))
        cash -= spend
        if old := held.get(o.symbol):
            total = old.units + units
            average = (old.units * old.entry_price + units * price) / total
            held[o.symbol] = replace(old, units=total, entry_price=average, parts=old.parts + 1)
        else:
            weight = o.amount * rules.parts
            held[o.symbol] = Position(
                o.symbol, units, price, date, o.stop, price, price, 0, 1, weight, 0, date
            )
        trades.append(
            {
                "symbol": o.symbol, "side": "buy", "date": date, "price": price,
                "units": units, "reason": o.reason, "net_return": None,
            }
        )  # fmt: skip

    for s, p in list(held.items()):
        row = trading(s)
        p = replace(p, days_held=p.days_held + 1, silent=0 if row is not None else p.silent + 1)
        held[s] = p
        if row is None:
            if p.silent > SILENT_DAYS:
                sell(p, p.price, "Stopped trading")
            continue
        level, reason = None, ""
        if rules.use_stop and p.stop:
            level, reason = p.entry_price * (1 - p.stop), "Stop loss reached"
        elif rules.trail:
            level = p.high * (1 - rules.trail)
            reason = f"Fell {rules.trail:.0%} from its highest price"
        if level is not None and row.low <= level and not row.open_down:
            sell(p, min(level, float(row.open)), reason)
            if rules.cooling_days and rules.use_stop:
                cooling[s] = rules.cooling_days
            elif rules.review_days:
                resting += 1
        elif p.days_held >= rules.hold_days and not row.close_down:
            sell(p, float(row.close), f"Held for {rules.hold_days} trading days")
        else:
            held[s] = replace(
                p, high=max(p.high, float(row.high)), price=float(row.close), price_date=date
            )
    days = state.days + 1
    if rules.review_days and days % rules.review_days == 0:
        resting = 0
    blocked = [o for o in sales if o.symbol in held]
    after = PlanState(max(cash, 0.0), held, cooling, days, day, blocked, resting)
    return after, trades


def rebase(state: PlanState, market: Market) -> PlanState:
    """Move saved prices to the newest adjusted prices.

    After a dividend or split the provider changes all older adjusted prices.
    """
    if state.last_date is None or state.last_date not in market.days:
        return state

    def factor(symbol: str, saved: float, date: str) -> float:
        """The same day's price now, compared with the saved one."""
        now = market.price(symbol, pd.Timestamp(date) if date else state.last_date)
        return now / saved if now and saved else 1.0

    positions = {}
    for s, p in state.positions.items():
        k = factor(s, p.price, p.price_date)
        positions[s] = replace(
            p, units=p.units / k, entry_price=p.entry_price * k, high=p.high * k, price=p.price * k
        )
    orders = [
        replace(o, limit=o.limit * k, close=o.close * k)
        for o in state.orders
        for k in [factor(o.symbol, o.close, o.price_date)]
    ]
    return replace(state, positions=positions, orders=orders)


def continue_plan(
    state: PlanState, market: Market, rules: PlanRules, until: pd.Timestamp
) -> tuple[PlanState, list[dict], pd.Series]:
    """Move the plan forward to `until`. A new plan starts there with buying orders only."""
    if state.last_date is None:
        state = replace(state, last_date=until)
        state = replace(state, orders=decide(state, market, until, rules))
        return state, [], pd.Series({until: state.value})
    state = rebase(state, market)
    trades: list[dict] = []
    values = {state.last_date: state.value}
    for day in market.days[(market.days > state.last_date) & (market.days <= until)]:
        state, done = advance(state, market, day, rules)
        state = replace(state, orders=decide(state, market, day, rules))
        trades += done
        values[day] = state.value
    return state, trades, pd.Series(values)


def average_share(
    market: Market, horizon: Horizon, start: pd.Timestamp, end: pd.Timestamp, every: int
) -> pd.Series:
    """Equal money in every share that could be ranked, chosen again after `every` days.

    It starts at 1 and pays no costs.
    """
    days = market.days[(market.days >= start) & (market.days <= end)]
    bars = market.bars[(market.bars.date >= start) & (market.bars.date <= end)]
    prices = bars.pivot(index="date", columns="symbol", values="adjusted_close")
    prices = prices.reindex(days).ffill()
    out = pd.Series(1.0, index=days)
    for i in range(0, len(days) - 1, every):
        part = prices.loc[days[i : i + every + 1], market.ranked(days[i], horizon).symbol]
        growth = (part / part.iloc[0]).mean(axis=1) if part.shape[1] else 1.0
        out.iloc[i : i + every + 1] = out.iloc[i] * growth
    return out


@dataclass
class PlanResult:
    equity: pd.Series
    average_share: pd.Series
    trades: pd.DataFrame

    @property
    def total_return(self) -> float:
        return float(self.equity.iloc[-1] / self.equity.iloc[0] - 1)

    @property
    def average_return(self) -> float:
        return float(self.average_share.iloc[-1] / self.average_share.iloc[0] - 1)

    @property
    def largest_fall(self) -> float:
        return float((self.equity / self.equity.cummax() - 1).min())


def run_plan(
    market: Market, rules: PlanRules, start: pd.Timestamp, end: pd.Timestamp
) -> PlanResult:
    state, _, _ = continue_plan(PlanState(), market, rules, start)
    _, trades, equity = continue_plan(state, market, rules, end)
    every = rules.review_days or rules.hold_days
    average = average_share(market, rules.horizon, start, end, every)
    return PlanResult(equity, average, pd.DataFrame(trades))


def compare_rules(
    bars: pd.DataFrame,
    securities: pd.DataFrame,
    plan: Literal["short", "long"],
    end: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """The plan with and without its extra rules. The average share pays no costs here."""
    full = PLANS[plan]
    versions = {"all rules": full}
    if plan == "short":
        versions |= {
            "no stop loss": replace(full, use_stop=False),
            "no market signal": replace(full, use_signal=False),
            "neither": replace(full, use_stop=False, use_signal=False),
        }
    else:
        versions["no safety exit"] = replace(full, trail=None)
    market = Market(bars, securities)
    start = market.days[SETTINGS.min_history[full.horizon] - 1]
    rows = []
    for name, rules in versions.items():
        r = run_plan(market, rules, start, end or market.days[-1])
        rows.append(
            {
                "version": name,
                "total_return": r.total_return,
                "average_share": r.average_return,
                "largest_fall": r.largest_fall,
                "trades": len(r.trades),
            }
        )
    return pd.DataFrame(rows)
