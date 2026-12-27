"""Daily prices from the closing files that the owner downloads from PSX by hand.

Nothing here connects to PSX. The files continue a price history downloaded earlier.
"""

import io
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd

from stockexpert.daily import BadData
from stockexpert.eodhd import DownloadError
from stockexpert.sample import COLUMNS

FIELDS = ["date", "symbol", "sector", "name", "open", "high", "low", "close", "volume", "previous"]
NUMBERS = ["open", "high", "low", "close", "volume", "previous"]
MARKS = ("XD", "XB", "XR")  # added to a symbol on the day a payment or new shares leave the price
LARGEST_MOVE = 0.15  # PSX stops a share at about 10% a day
SAME = 0.0005
LARGEST_FILE = 20_000_000
CHANGES = "changes.csv"
SECTORS = {
    "0801": "Automobile Assembler",
    "0802": "Automobile Parts & Accessories",
    "0803": "Cable & Electrical Goods",
    "0804": "Cement",
    "0805": "Chemical",
    "0806": "Close-End Mutual Fund",
    "0807": "Commercial Banks",
    "0808": "Engineering",
    "0809": "Fertilizer",
    "0810": "Food & Personal Care Products",
    "0811": "Glass & Ceramics",
    "0812": "Insurance",
    "0813": "Investment Banks & Companies",
    "0814": "Jute",
    "0815": "Leasing Companies",
    "0816": "Leather & Tanneries",
    "0818": "Miscellaneous",
    "0819": "Modarabas",
    "0820": "Oil & Gas Exploration Companies",
    "0821": "Oil & Gas Marketing Companies",
    "0822": "Paper, Board & Packaging",
    "0823": "Pharmaceuticals",
    "0824": "Power Generation & Distribution",
    "0825": "Refinery",
    "0826": "Sugar & Allied Industries",
    "0827": "Synthetic & Rayon",
    "0828": "Technology & Communication",
    "0829": "Textile Composite",
    "0830": "Textile Spinning",
    "0831": "Textile Weaving",
    "0832": "Tobacco",
    "0833": "Transport",
    "0834": "Vanaspati & Allied Industries",
    "0835": "Woollen",
    "0836": "Real Estate Investment Trust",
    "0837": "Exchange Traded Funds",
    "0838": "Property",
    "0839": "Apparel",
}


def _text(file: Path) -> str:
    data = file.read_bytes()
    if data.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            inside = [i for i in z.infolist() if not i.is_dir()]
            if len(inside) != 1 or inside[0].file_size > LARGEST_FILE:
                raise ValueError("it should hold one price list")
            data = z.read(inside[0])
    if b"\0" in data or data.startswith(b"\x1f"):
        raise ValueError("it is packed in a way this program cannot open")
    return data.decode("utf-8-sig", errors="replace")


def read_file(file: Path) -> pd.DataFrame:
    """The shares in one "Market Summary (Closing)" file, without futures."""
    try:
        rows = [line.split("|") for line in _text(file).splitlines() if line.strip()]
        if not rows or any(len(r) < len(FIELDS) for r in rows):
            raise ValueError("it is not a PSX closing price list")
        table = pd.DataFrame([r[: len(FIELDS)] for r in rows], columns=FIELDS)
        table = table.apply(lambda c: c.str.strip())
        table = table[~table.symbol.str.contains("-")].reset_index(drop=True)
        table["date"] = pd.to_datetime(table.date, format="%d%b%Y").astype("datetime64[ns]")
        table[NUMBERS] = table[NUMBERS].apply(pd.to_numeric)
        table["volume"] = table.volume.astype("int64")
        if table.date.nunique() != 1:
            raise ValueError("it should hold prices of exactly one day")
        traded = table[table.volume > 0]
        if (traded.high < traded.low).mean() > 0.01:
            raise ValueError("its columns are not in the expected order")
    except (ValueError, zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
        raise BadData(f"{file.name} cannot be used: {error}") from None
    return table[["symbol", "sector", "name", "date", *NUMBERS]]


def _changes(folder: Path) -> dict[tuple[str, pd.Timestamp], tuple[float, float]]:
    """Splits and dividends that the owner wrote down: new shares per old, rupees per share."""
    file = folder / CHANGES
    if not file.exists():
        return {}
    try:
        t = pd.read_csv(file, dtype={"symbol": str})
        t["date"] = pd.to_datetime(t.date, format="%Y-%m-%d").astype("datetime64[ns]")
        split = pd.to_numeric(t.split).fillna(1.0)
        dividend = pd.to_numeric(t.dividend).fillna(0.0)
        if not ((split > 0).all() and (dividend >= 0).all()):
            raise ValueError("a split must be above 0 and a dividend cannot be negative")
        return dict(zip(zip(t.symbol, t.date, strict=True),
                        zip(split, dividend, strict=True), strict=True))  # fmt: skip
    except (ValueError, KeyError, AttributeError) as error:
        raise BadData(f"{CHANGES} cannot be used: {error}") from None


class PsxFiles:
    """Gives the daily job the same answers as the online price service."""

    def __init__(self, folder: Path, history: pd.DataFrame, shares: pd.DataFrame):
        end = history.date.max()
        by_day = {}
        for file in sorted(f for f in folder.glob("*") if f.is_file() and f.name != CHANGES):
            table = read_file(file)
            if table.date[0] > end:
                by_day[table.date[0]] = table
        if not by_day:
            raise BadData(f"there is no new file in {folder}. Download Market Summary (Closing) "
                          "from PSX and put it there.")  # fmt: skip
        known = set(history.symbol) | set(shares.symbol)
        changes = _changes(folder)
        last = history.sort_values("date").groupby("symbol").close.last().to_dict()
        # Older prices were adjusted up to the last day of the history.
        self._factors: dict[str, list[tuple[pd.Timestamp, float]]] = {}
        self._problems: dict[str, str] = {}
        self._sectors: dict[str, str] = {}
        names: dict[str, str] = {}
        frames = [history[COLUMNS]]
        before = end
        for day in sorted(by_day):
            table = by_day[day]
            plain = [
                s[:-2] if s not in known and s.endswith(MARKS) and s[:-2] in known else s
                for s in table.symbol
            ]
            table = table.assign(symbol=plain, adjusted_close=table.close)
            seen = table[table.symbol.isin(last)]
            expected = seen.symbol.map(last)
            different = (seen.previous / expected - 1).abs() > SAME
            if len(seen) and different.mean() > 0.5:
                raise BadData(f"a file is missing between {before.date()} and {day.date()}")
            for r in table.itertuples():
                if r.symbol in last:
                    self._compare(r, day, last[r.symbol], changes.get((r.symbol, day)))
                if r.close > 0:
                    last[r.symbol] = r.close
            self._sectors |= {
                s: SECTORS[c] for s, c in zip(table.symbol, table.sector, strict=True)
                if c in SECTORS
            }  # fmt: skip
            names |= dict(zip(table.symbol, table.name, strict=True))
            frames.append(table[COLUMNS])
            before = day
        bars = pd.concat(frames, ignore_index=True).sort_values(["symbol", "date"])
        self._bars = {s: self._adjust(s, g, end) for s, g in bars.groupby("symbol")}
        new = [s for s in names if s not in set(shares.symbol)]
        added = pd.DataFrame(
            {"symbol": new, "name": [names[s] for s in new], "type": "Unknown", "active": True}
        )
        listed = shares[shares.active][["symbol", "name", "type", "active"]]
        self._listed = pd.concat([listed, added], ignore_index=True) if new else listed

    def _compare(self, row, day, close: float, change: tuple[float, float] | None) -> None:
        """Finds how much of today's move is a dividend or split and not a gain or loss."""
        if change:
            split, dividend = change
            factor = (close - dividend) / close / split
        else:
            factor = row.previous / close if row.previous > 0 else 1.0
            if abs(factor - 1) <= SAME:
                factor = 1.0
        if factor <= 0 or (row.close > 0 and abs(row.close / (close * factor) - 1) > LARGEST_MOVE):
            self._problems[row.symbol] = (
                f"{row.symbol} moved from {close:g} to {row.close:g} on {day.date()}. "
                f"If it was split or paid a dividend, add it to {CHANGES}"
            )
        elif factor != 1:
            self._factors.setdefault(row.symbol, []).append((day, factor))

    def _adjust(self, symbol: str, bars: pd.DataFrame, end: pd.Timestamp) -> pd.DataFrame:
        bars = bars.reset_index(drop=True)
        old = bars.date <= end
        if old.any():
            newest = bars[old].iloc[-1]
            bars.loc[old, "adjusted_close"] *= newest.close / newest.adjusted_close
        for day, factor in self._factors.get(symbol, []):
            bars.loc[bars.date < day, "adjusted_close"] *= factor
        return bars

    def list_symbols(self) -> pd.DataFrame:
        return self._listed.assign(sector=self._listed.symbol.map(self._sectors))

    def sectors(self) -> dict[str, str]:
        return dict(self._sectors)

    def get_bars(self, symbol: str, start: date) -> pd.DataFrame:
        if symbol in self._problems:
            raise DownloadError(self._problems[symbol])
        if symbol not in self._bars:
            raise DownloadError(f"{symbol} has no prices", 404)
        bars = self._bars[symbol]
        return bars[bars.date >= pd.Timestamp(start)].reset_index(drop=True)
