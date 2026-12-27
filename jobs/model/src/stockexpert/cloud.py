"""Keeps the saved prices of the free plan in Supabase, together with this folder.

The daily job on GitHub and the website both use this. Only one of them runs at a time and they
share the count of today's requests, so together they stay within the free limit.
"""

import csv
import io
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path

from stockexpert.eodhd import EodhdClient
from stockexpert.refresh import STATE, Refresher, load, merge, places, save, write
from stockexpert.store import Store

EVENTS = ("div", "splits")


def _newer(a: str | None, b: str | None) -> bool:
    return bool(a) and (not b or datetime.fromisoformat(a) > datetime.fromisoformat(b))


def merge_states(a: dict, b: dict) -> dict:
    """The newest of each. The number of requests of one day is the highest that either knows."""
    out = {}
    for part in ("fetched", "events"):
        mine, other = a.get(part, {}), b.get(part, {})
        out[part] = mine | {s: t for s, t in other.items() if _newer(t, mine.get(s))}
    used = [x["used"] for x in (a, b) if x.get("used")]
    if used:
        out["used"] = max(used, key=lambda u: (u["day"], u["n"]))
    if probe := (b if _newer(b.get("probe"), a.get("probe")) else a).get("probe"):
        out["probe"] = probe
    last = b if _newer(b.get("ran"), a.get("ran")) else a
    return out | {k: last[k] for k in ("ran", "problem") if k in last}


def update(
    store: Store,
    client: EodhdClient,
    folder: Path,
    clock: Callable[[], datetime],
    watch: Iterable[str] = (),
    since: date | None = None,
) -> dict | None:
    """One turn: take what Supabase has, ask for new prices and save them in both places.

    None when the other place is busy. With `since`, older days are not taken from Supabase.
    """
    with store.only_one() as mine:
        if not mine:
            return None
        _take(store, folder, since)
        try:
            return Refresher(folder, client, clock).run([*watch, *store.owned()])
        finally:
            _give(store, folder)


def publish(store: Store, page: Path) -> None:
    """Sends the finished share pages to the website, unless it already has newer ones."""
    made = datetime.fromtimestamp(page.stat().st_mtime, UTC)
    store.save_page(page.read_text(encoding="utf8"), made)


def _take_lists(store: Store, folder: Path) -> None:
    """The names, sectors and Shariah list, on a computer that has none."""
    shares, shariah = store.lists()
    names = [{"Code": s, "Name": name, "Type": kind} for s, name, kind, _ in shares]
    text = io.StringIO()
    rows = [(s, sector) for s, _, _, sector in shares if sector]
    csv.writer(text, lineterminator="\n").writerows([("symbol", "sector"), *rows])
    write(folder.parent / "sectors.csv", text.getvalue())
    if shariah:
        save(folder.parent / "shariah.json", shariah)
    save(folder / "active.json", names)


def _take(store: Store, folder: Path, since: date | None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "active.json").exists():
        _take_lists(store, folder)
    here, there = load(folder / STATE, {}), store.price_state()
    known = places(folder)
    where = {}
    for symbol, followed in store.followed().items():
        where[symbol] = known.get(symbol) or (folder / "own" if followed == "own" else folder)
        where[symbol].mkdir(parents=True, exist_ok=True)

    def wanted(part: str, kinds: tuple[str, ...]) -> list[str]:
        new, old = there.get(part, {}), here.get(part, {})
        return [
            s
            for s, place in where.items()
            if _newer(new.get(s), old.get(s))
            or not all((place / f"{k}-{s}.json").exists() for k in kinds)
        ]

    def add(kind: str, symbol: str, new: list[dict]) -> None:
        file = where[symbol] / f"{kind}-{symbol}.json"
        old = load(file, [])
        rows = merge(old, new)
        if rows != old or not file.exists():
            save(file, rows)

    symbols = wanted("events", EVENTS)
    events = store.events(symbols)
    for s in symbols:
        for kind in EVENTS:
            add(kind, s, events.get((s, kind), []))
    symbols = wanted("fetched", ("eod",))
    prices = store.prices(symbols, since)
    for s in symbols:
        add("eod", s, prices.get(s, []))
    # Last, so that a stop in the middle only means that the same prices are taken again.
    if there:
        save(folder / STATE, merge_states(here, there))


def _give(store: Store, folder: Path) -> None:
    here, there = load(folder / STATE, {}), store.price_state()
    known, saved = store.followed(), places(folder)

    def changed(part: str) -> list[str]:
        new, old = here.get(part, {}), there.get(part, {})
        return [s for s in saved if s not in known or _newer(new.get(s), old.get(s))]

    names = {x["Code"]: x for x in load(folder / "active.json", [])}
    file, sectors = folder.parent / "sectors.csv", {}
    if file.exists():
        with file.open(encoding="utf8", newline="") as f:
            sectors = {r["symbol"].strip(): r["sector"].strip() for r in csv.DictReader(f)}
    shares = [
        (
            s,
            names.get(s, {}).get("Name") or s,
            names.get(s, {}).get("Type") or "Common Stock",
            sectors.get(s) or None,
            "own" if place.name == "own" else "index",
        )
        for s, place in saved.items()
        if s not in known
    ]
    prices = {s: load(saved[s] / f"eod-{s}.json", []) for s in changed("fetched")}
    events = {
        (s, kind): load(saved[s] / f"{kind}-{s}.json", [])
        for s in changed("events")
        for kind in EVENTS
    }
    shariah = load(folder.parent / "shariah.json", None)
    store.save_collected(shares, prices, events, merge_states(there, here), shariah)
