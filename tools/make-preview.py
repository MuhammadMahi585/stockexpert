"""Builds data/preview.html: the website design with real prices, dividends and headlines inside.

The result stays in data/, which git ignores, because the price data may not be shared.
Run from the main folder: jobs/model/.venv/Scripts/python tools/make-preview.py
"""

import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from stockexpert.dividends import rank_dividends, restate
from stockexpert.eodhd import EodhdClient
from stockexpert.market import market_signal
from stockexpert.plan import stop_fraction
from stockexpert.quality import clean, drop_unfinished, trading_days
from stockexpert.ranking import rank_stocks
from stockexpert.refresh import common_day, write
from stockexpert.trading import simulate
from stockexpert.universe import eligible

SAVED = Path("data/eodhd")
SHORT = ["mom_3m", "rel_1m", "near_high", "vol_trend", "low_vol_60"]
LONG_WEIGHTS = [0.4, 0.2, 0.2, 0.2]
FEEDS = [
    ("pk", "Dawn", "https://www.dawn.com/feeds/business"),
    ("pk", "Business Recorder", "https://www.brecorder.com/feeds/markets"),
    ("pk", "Express Tribune", "https://tribune.com.pk/feed/business"),
    ("w", "BBC", "https://feeds.bbci.co.uk/news/business/rss.xml"),
]


class Saved(EodhdClient):
    """Reads the saved replies instead of asking EODHD again."""

    def _get(self, path: str, **_: str) -> list[dict]:
        kind, name = path.split("/")
        file = SAVED / f"{kind}-{name.removesuffix('.KAR')}.json"
        return json.loads(file.read_text(encoding="utf8")) if file.exists() else []


def tidy(name: str) -> str:
    name = re.sub(
        r"(Ltd|Limited)XSD$", r"\1", name.replace("\ufffd", " ").replace("\xa0", " ")
    )
    return re.sub(r"[ .,]*\b(Ltd|Limited|Private)\b\.?", "", name).strip()


def headlines() -> list[dict]:
    """Titles and links only, from the feeds that these news sites publish for readers."""
    found = []
    for region, source, address in FEEDS:
        try:
            reply = httpx.get(
                address, timeout=15, follow_redirects=True
            ).raise_for_status()
            if b"<!ENTITY" in reply.content:
                continue
            for item in ET.fromstring(reply.content).iter("item"):  # noqa: S314
                link = (item.findtext("link") or "").strip()
                title = html.unescape(item.findtext("title") or "").strip()
                when = parsedate_to_datetime(item.findtext("pubDate") or "")
                if title and link.startswith("https://"):
                    found.append({"r": region, "s": source, "t": title, "u": link,
                                  "at": int(when.timestamp() * 1000)})  # fmt: skip
        except (httpx.HTTPError, ET.ParseError, ValueError, TypeError) as error:
            print(f"{source}: no headlines ({type(error).__name__})")
    newest = datetime.now(UTC).timestamp() * 1000
    found = [n for n in found if newest - n["at"] < 3 * 864e5]
    by_region = [
        sorted((n for n in found if n["r"] == r), key=lambda n: -n["at"])[:12]
        for r in ("pk", "w")
    ]
    return sorted(sum(by_region, []), key=lambda n: -n["at"])


client = Saved("not used", http=object())
symbols = sorted(p.stem.removeprefix("eod-") for p in SAVED.glob("eod-*.json"))
bars = pd.concat(
    [client.get_bars(s, date(2000, 1, 1)) for s in symbols], ignore_index=True
)
everything, _ = clean(bars)
# With the free plan the companies are updated in turn. Ranks compare all of them, so they use
# the newest day that all have; each share also shows its own newest price.
bars = everything[everything.date <= pd.Timestamp(common_day(SAVED, symbols))]
bars, _ = drop_unfinished(bars)
paid = pd.concat(
    [
        restate(s, client._get(f"div/{s}.KAR"), client._get(f"splits/{s}.KAR"))
        for s in symbols
    ],
    ignore_index=True,
)
listed = pd.DataFrame(json.loads((SAVED / "active.json").read_text(encoding="utf8")))
listed = listed.rename(columns={"Code": "symbol", "Name": "name", "Type": "type"})
listed = listed[listed.symbol.isin(symbols)].assign(active=True)
listed["name"] = listed.name.map(tidy)
sectors = pd.read_csv("data/sectors.csv").set_index("symbol").sector
listed["sector"] = listed.symbol.map(sectors)
names = listed.set_index("symbol").name
days = trading_days(bars)
day = days[-1]
shown_day = day.strftime("%a %d %b %Y").replace(" 0", " ")

ranked = rank_dividends(bars, paid, listed, day)
ranked = ranked.assign(name=ranked.symbol.map(names))
ranked = ranked.merge(bars.loc[bars.date == day, ["symbol", "close"]], on="symbol")
dividends = {
    "date": shown_day,
    "checked": len(symbols),
    "rows": json.loads(ranked.to_json(orient="records", double_precision=4)),
}

adjusted = (
    bars.pivot(index="date", columns="symbol", values="adjusted_close")
    .loc[days]
    .ffill()
)
moves = adjusted.pct_change(fill_method=None)
value = (
    (bars.close * bars.volume)
    .groupby([bars.date, bars.symbol])
    .sum()
    .unstack()
    .loc[days]
)
short = rank_stocks(bars, listed, day, "1m").set_index("symbol")
all_stops = stop_fraction(bars, day, symbols).dropna()

# An early look at the long list. The rule needs 252 trading days and the free data has fewer.
p = adjusted[short.index]
parts = pd.DataFrame(
    {
        "trend": p.iloc[-22] / p.iloc[0] - 1,
        "above": p.iloc[-1] / p.iloc[-200:].mean() - 1,
        "steady": -moves[short.index].std(),
        "falls": (p / p.cummax() - 1).min(),
    }
).rank(pct=True)
total = (parts * LONG_WEIGHTS).sum(axis=1)
long_rank = total.rank(ascending=False, method="first").astype(int)

market = market_signal(bars, day, listed)
average = (1 + moves.mean(axis=1).fillna(0)).cumprod()


def replay() -> dict:
    """What the short-term lists would have done, each made only from prices known that day."""
    lists, luck, double = [], [], [[], []]
    random = np.random.default_rng(7)
    for i in range(len(days) - 21, 129, -20):
        made = days[i]
        order = rank_stocks(bars, listed, made, "1m").symbol.tolist()
        if len(order) < 20:
            continue
        # A share that could not be bought earns nothing, as unused cash.
        trades = {t.symbol: t for t in simulate(bars, order, made, 20)}
        net = np.array([trades[s].net_return or 0.0 for s in order])
        twice = np.where(net == 0, 0, (1 + net) * (0.995 / 1.005) - 1)
        luck.append(
            net[random.random((1000, len(order))).argsort(axis=1)[:, :10]].mean(axis=1)
        )
        double[0].append(twice[:10].mean())
        double[1].append(twice.mean())
        text = [days[k].strftime("%d %b %Y").lstrip("0") for k in (i, i + 1, i + 20)]
        lists.append(
            {
                "made": text[0],
                "bought": text[1],
                "sold": text[2],
                "picks": float(net[:10].mean()),
                "average": float(net.mean()),
                "rows": [
                    {
                        "sym": s,
                        "in": t.entry_price,
                        "out": t.exit_price,
                        "r": t.net_return,
                    }
                    for s, t in ((s, trades[s]) for s in order[:10])
                ],
            }
        )
    total = np.prod([1 + x["picks"] for x in lists])
    return {
        "lists": lists[::-1],
        "random": float((total > np.prod(1 + np.array(luck), axis=0)).mean()),
        "double": [float(np.prod(1 + np.array(x)) - 1) for x in double],
    }


def change(prices: pd.Series, n: int) -> float | None:
    prices = prices.dropna()
    return float(prices.iloc[-1] / prices.iloc[-1 - n] - 1) if len(prices) > n else None


def latest(b: pd.DataFrame) -> dict:
    """The newest price of one share, its date, and the days after the common day."""
    last, later = b.iloc[-1], b[b.date > day]
    return {
        "price": float(last.close),
        "on": last.date.strftime("%Y-%m-%d"),
        "newer": [
            [d.strftime("%Y-%m-%d"), float(f"{x:.5g}")]
            for d, x in zip(later.date, later.adjusted_close, strict=True)
        ],
    }


def company(s: str) -> dict:
    a, m = adjusted[s].dropna(), moves[s].dropna()
    row = {
        "sym": s, "name": names[s], "sec": sectors.get(s, "Not known"),
        **latest(everything[everything.symbol == s]),
        "hist": [float(f"{x:.5g}") for x in a], "sd": float(m.iloc[-120:].std()),
        "m1": change(a, 21), "m3": change(a, 63), "y1": float(a.iloc[-1] / a.iloc[0] - 1),
        "high": float(a.max()), "low": float(a.min()), "days": len(a),
        "fall": float((a / a.cummax() - 1).min()),
        "best": float(m.max()), "worst": float(m.min()), "up": float((m > 0).mean()),
        "traded": float(value[s].iloc[-60:].median(skipna=True) or 0),
        "above": float(a.iloc[-1] / a.iloc[-200:].mean() - 1),
        "stop": float(all_stops.get(s, 0.12)),
    }  # fmt: skip
    if s in short.index:
        r = short.loc[s]
        row |= {"risk": r.risk, "caution": r.caution,
                "h1": {"rank": int(r["rank"]), "score": float(r.score),
                       "g": [round(r.signals[k]) for k in SHORT]},
                "h12": {"rank": int(long_rank[s]),
                        "score": float(100 * (1 - long_rank[s] / len(total))),
                        "g": [round(100 * x) for x in parts.loc[s]]}}  # fmt: skip
    return row


def others() -> list[dict]:
    """Shares outside the KSE-100 that somebody owns: a price and a stop, but no rank."""
    own, rows = Saved("not used", http=object()), []
    folder = SAVED / "own"
    own._get = lambda path, **_: json.loads(
        (folder / f"{path.replace('/', '-').removesuffix('.KAR')}.json").read_text(
            encoding="utf8"
        )
    )
    codes = json.loads((SAVED / "active.json").read_text(encoding="utf8"))
    known = {x["Code"]: tidy(x["Name"]) for x in codes}
    for s in sorted(p.stem.removeprefix("eod-") for p in folder.glob("eod-*.json")):
        b, _ = clean(own.get_bars(s, date(2000, 1, 1)))
        closes = b.set_index("date").adjusted_close.reindex(days).ffill().dropna()
        if s in symbols or b.empty or b.date.min() > day:
            continue
        stop = stop_fraction(b, min(day, b.date.max()), [s]).dropna()
        rows.append({
            "sym": s, "name": known.get(s, s), "sec": sectors.get(s, "Not known"),
            **latest(b), "hist": [float(f"{x:.5g}") for x in closes],
            "stop": float(stop.get(s, 0.12)), "out": True,
        })  # fmt: skip
    return rows


real = {
    "date": shown_day,
    "day": day.strftime("%Y-%m-%d"),
    "days": len(days),
    "signal": {"level": market.level, "good": market.good, "checks": market.checks},
    "average": [round(float(x), 4) for x in average],
    "avg": {
        "m1": change(average, 21),
        "m3": change(average, 63),
        "y1": float(average.iloc[-1] - 1),
    },
    "rows": [company(s) for s in symbols],
    "others": others(),
    "dates": [d.strftime("%Y-%m-%d") for d in days],
    "news": headlines(),
    "record": replay(),
    "left": eligible(bars, listed, day, "1m")
    .query("not eligible")
    .reason.value_counts()
    .to_dict(),
    "made": int(datetime.now(UTC).timestamp() * 1000),
}


def script(name: str, data: dict) -> str:
    text = json.dumps(
        data, allow_nan=False, default=lambda x: x.item() if hasattr(x, "item") else x
    )
    return f"window.{name}=" + text.replace("<", "\\u003c") + ";\n"


# The Shariah status comes from PSX's own notice, read by tools/read-shariah.py.
if (halal := Path("data/shariah.json")).exists():
    notice = json.loads(halal.read_text(encoding="utf8"))
    known = notice.pop("rows")
    real["shariah"] = notice
    for row in real["rows"] + real["others"]:
        if row["sym"] in known:
            row["shariah"] = known[row["sym"]]

inside = script("REAL_DIVIDENDS", dividends) + script("REAL_SHARES", real)
page = Path("design/screens-v3.html").read_text(encoding="utf8")
marker = '<script src="../data/dividends.js"></script>'
if marker not in page:
    raise SystemExit("the place for the data was not found in the design")
page = page.replace(marker, f"<script>{inside}</script>")
planner = Path("design/plan.js").read_text(encoding="utf8")
page = page.replace('<script src="plan.js"></script>', f"<script>{planner}</script>")
page = page.replace(
    "url(login-background.webp)", "url(../design/login-background.webp)"
)
write(Path("data/preview.html"), page)
print(f"{len(symbols)} companies, {len(short)} ranked, {len(real['news'])} headlines, "
      f"prices of {shown_day}, market signal: {market.level}")  # fmt: skip
