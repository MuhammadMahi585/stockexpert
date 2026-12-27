"""Keeps the saved prices fresh with the free EODHD plan: at most 20 requests a day.

The shares people own come first. The other shares that trade enough follow in turn, oldest
first, and shares that hardly trade are asked once a month. Dividends and splits cost extra
requests, so they are asked only after a drop at the opening, or when they are two months old.
"""

import json
import os
import statistics
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from stockexpert.config import SETTINGS
from stockexpert.eodhd import EXCHANGE, DownloadError, EodhdClient

LIMIT = 20
PAKISTAN = timezone(timedelta(hours=5))  # the country has no summer time
READY = 19  # the closing prices of the day are normally published by this hour
SURE = timedelta(hours=12)  # after this, a missing price means there was no trading
PROBE = timedelta(hours=3)
OLD_EVENTS = timedelta(days=60)
SLOW = timedelta(days=30)
GAP, BIG_GAP = -0.02, -0.07
STATE = "refresh.json"


def last_close(now: datetime) -> date:
    """The newest weekday whose closing prices should be available."""
    local = now.astimezone(PAKISTAN)
    day = local.date() if local.hour >= READY else local.date() - timedelta(days=1)
    while day.weekday() > 4:
        day -= timedelta(days=1)
    return day


def _ready(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, READY, tzinfo=PAKISTAN)


def merge(old: list[dict], new: list[dict]) -> list[dict]:
    rows = {r["date"]: r for r in old} | {r["date"]: r for r in new}
    return [rows[d] for d in sorted(rows)]


def save(path: Path, data: object) -> None:
    write(path, json.dumps(data))


def write(path: Path, text: str) -> None:
    """All or nothing, so that a stop in the middle cannot damage a file."""
    part = path.with_suffix(".part")
    part.write_text(text, encoding="utf8", newline="\n")
    for wait in (0.1, 0.5, 2, None):
        try:
            os.replace(part, path)
            return
        except PermissionError:  # Windows: another program is reading it
            if wait is None:
                raise
            time.sleep(wait)


def _load(path: Path, empty: object) -> object:
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else empty


def _busy(rows: list[dict]) -> bool:
    """Half the amount needed for a rank, so a share close to the limit stays fresh."""
    value = [(r["close"] or 0) * (r["volume"] or 0) for r in rows[-60:]]
    return bool(value) and statistics.median(value) >= SETTINGS.min_traded_value / 2


def _covered(rows: list[dict], fetched: str | None) -> date:
    """The day up to which nothing is missing for a share."""
    last = date.fromisoformat(rows[-1]["date"]) if rows else date.min
    if fetched is None:
        return last
    asked = datetime.fromisoformat(fetched)
    day = last_close(asked)
    if asked - _ready(day) < SURE:
        day -= timedelta(days=1)  # the price may still have been on its way
        while day.weekday() > 4:
            day -= timedelta(days=1)
    return max(last, day)


def _places(folder: Path) -> dict[str, Path]:
    """Where each share is saved. Shares outside the KSE-100 are in a folder of their own."""
    files = [*folder.glob("eod-*.json"), *(folder / "own").glob("eod-*.json")]
    return {f.stem.removeprefix("eod-"): f.parent for f in reversed(files)}


def common_day(folder: Path, symbols: list[str]) -> date:
    """The newest day for which every share that trades enough has been asked."""
    state = _load(folder / STATE, {})
    days = []
    for s in symbols:
        rows = _load(folder / f"eod-{s}.json", [])
        if _busy(rows):
            days.append(_covered(rows, state.get("fetched", {}).get(s)))
    return min(days)


class _Used(Exception):
    """Today's free requests are used."""


class Refresher:
    def __init__(self, folder: Path, client: EodhdClient, clock: Callable[[], datetime]):
        self.folder, self.client, self.clock = folder, client, clock
        self.state = {"fetched": {}, "events": {}} | _load(folder / STATE, {})
        # Every try counts, also a failed one, because the service counts it too.
        client._http.event_hooks["request"].append(self._count)

    def _used(self) -> int:
        today = str(self.clock().astimezone(UTC).date())  # the service starts a new day in UTC
        used = self.state.get("used", {})
        return used.get("n", 0) if used.get("day") == today else 0

    def _count(self, _: httpx.Request) -> None:
        n = self._used()
        if n >= LIMIT:
            raise _Used
        self.state["used"] = {"day": str(self.clock().astimezone(UTC).date()), "n": n + 1}
        save(self.folder / STATE, self.state)

    def _ask(self, kind: str, symbol: str, start: str) -> list[dict]:
        more = {"period": "d"} if kind == "eod" else {}
        return self.client._get(f"{kind}/{symbol}.{EXCHANGE}", **{"from": start}, **more)

    def _prices(self, symbol: str, place: Path) -> list[dict]:
        """Saves the new prices and returns the new days with the day before them."""
        path = place / f"eod-{symbol}.json"
        old = _load(path, [])
        start = date.fromisoformat(old[-1]["date"]) - timedelta(days=7) if old else date(2000, 1, 1)
        new = self._ask("eod", symbol, str(start))
        for r in new:
            numbers = [r.get(k) for k in ("open", "high", "low", "close", "volume")]
            if not all(isinstance(v, int | float) and v >= 0 for v in numbers) or not r["close"]:
                raise DownloadError(f"eod/{symbol}: a price is missing")
            date.fromisoformat(r["date"])
        rows = merge(old, new)
        save(path, rows)
        self.state["fetched"][symbol] = self.clock().isoformat()
        added = len(rows) - len(old)
        return rows[-added - 1 :] if added > 0 else []

    def _events(self, symbol: str, place: Path, kinds: tuple[str, ...]) -> None:
        for kind in kinds:
            path = place / f"{kind}-{symbol}.json"
            save(path, merge(_load(path, []), self._ask(kind, symbol, "2000-01-01")))
        self.state["events"][symbol] = self.clock().isoformat()

    def run(self, watch: list[str]) -> dict:
        now, places = self.clock(), _places(self.folder)
        target, changed, problem = last_close(now), False, ""
        rows = {s: _load(p / f"eod-{s}.json", []) for s, p in places.items()}
        cover = {s: _covered(r, self.state["fetched"].get(s)) for s, r in rows.items()}
        watch = [s for s in dict.fromkeys(watch) if s in places]
        watch.sort(key=lambda s: cover[s])  # nobody waits for ever when people own many shares
        turn = sorted((s for s in places if s not in watch), key=lambda s: (cover[s], s))
        slow = [s for s in turn if not _busy(rows[s])]
        slow = [s for s in slow if now - _ready(cover[s]) > SLOW][:1]
        busy = [s for s in turn if _busy(rows[s])]
        due = [s for s in watch + slow + busy if cover[s] < target]
        local = now.astimezone(PAKISTAN)
        closing_later = local.weekday() < 5 and 5 <= local.hour < READY
        kept = len(watch) + 1 if closing_later else 0  # for this evening's own shares
        early = now - _ready(target) < SURE
        probed = self.state.get("probe")
        if early and probed and now - datetime.fromisoformat(probed) < PROBE:
            due = []
        try:
            for i, s in enumerate(due):
                if s not in watch and self._used() >= LIMIT - kept:
                    break
                fresh = self._prices(s, places[s])
                changed = changed or bool(fresh)
                if early and i == 0 and (not fresh or fresh[-1]["date"] != str(target)):
                    self.state["probe"] = now.isoformat()
                    break  # today's prices are not published yet, or the market was closed
                drop = min(
                    (b["open"] / a["close"] - 1 for a, b in zip(fresh, fresh[1:], strict=False)
                     if a["close"] and b["open"]), default=0,
                )  # fmt: skip
                if drop <= GAP:
                    self._events(s, places[s], ("div", "splits") if drop <= BIG_GAP else ("div",))
            else:
                changed = self._old_events(now, places, rows, watch + busy) or changed
        except _Used:
            pass
        except (DownloadError, KeyError, TypeError, ValueError) as error:
            # A DownloadError never holds the key or an address.
            problem = str(error) if isinstance(error, DownloadError) else type(error).__name__
        self.state |= {"ran": now.isoformat(), "problem": problem}
        save(self.folder / STATE, self.state)
        return {"changed": changed, "problem": problem, "asked": self.state.get("used", {})}

    def _old_events(self, now: datetime, places: dict, rows: dict, symbols: list[str]) -> bool:
        """At most two shares a day have their dividend list checked without a reason."""

        def checked(s: str) -> datetime:
            if s in self.state["events"]:
                return datetime.fromisoformat(self.state["events"][s])
            return _ready(date.fromisoformat(rows[s][-1]["date"])) if rows[s] else now

        old = sorted((s for s in symbols if now - checked(s) > OLD_EVENTS), key=checked)[:2]
        for s in old:
            self._events(s, places[s], ("div",))
        return bool(old)
