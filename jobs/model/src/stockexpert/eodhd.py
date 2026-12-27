"""The only file that contacts EODHD. Errors never contain the key or a full address."""

import threading
import time
from collections.abc import Callable
from datetime import date

import httpx
import pandas as pd

from stockexpert.sample import COLUMNS

BASE = "https://eodhd.com/api"
EXCHANGE = "KAR"
ATTEMPTS = 3
PER_MINUTE = 900  # the provider allows 1,000


class DownloadError(Exception):
    """A download failed or the reply was not usable."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class EodhdClient:
    def __init__(
        self,
        api_key: str,
        http: httpx.Client | None = None,
        base: str = BASE,
        wait: float = 2.0,
        per_minute: int = PER_MINUTE,
    ):
        self._key = api_key
        self._http = http or httpx.Client(timeout=30)
        self._base = base
        self._wait = wait
        self._gap = 60 / per_minute
        self._next = 0.0
        self._lock = threading.Lock()

    def _take_turn(self) -> None:
        """Waits so that all threads together stay under the limit."""
        with self._lock:
            now = time.monotonic()
            turn = max(now, self._next)
            self._next = turn + self._gap
        time.sleep(turn - now)

    def _get(self, path: str, **params: str) -> list[dict]:
        params |= {"fmt": "json", "api_token": self._key}
        problem, status = "", None
        for attempt in range(ATTEMPTS):
            if attempt:
                time.sleep(self._wait * attempt)
            self._take_turn()
            try:
                reply = self._http.get(f"{self._base}/{path}", params=params)
            except httpx.TransportError as error:
                # The original message can hold the address, so only its type is kept.
                problem = type(error).__name__
                continue
            if reply.status_code == 200:
                return self._rows(path, reply)
            status = reply.status_code
            problem = f"status {status}"
            if reply.status_code != 429 and reply.status_code < 500:
                break
        raise DownloadError(f"{path}: {problem}", status)

    @staticmethod
    def _rows(path: str, reply: httpx.Response) -> list[dict]:
        try:
            rows = reply.json()
        except ValueError:
            raise DownloadError(f"{path}: reply was not data") from None
        if not isinstance(rows, list):
            raise DownloadError(f"{path}: reply was an error message")
        return rows

    def list_symbols(self, delisted: bool = False) -> pd.DataFrame:
        path = f"exchange-symbol-list/{EXCHANGE}"
        rows = self._get(path, **({"delisted": "1"} if delisted else {}))
        if not rows and not delisted:
            raise DownloadError(f"{path}: no shares in the list")
        try:
            data = [
                (r["Code"], r["Name"] or r["Code"], r["Type"] or "Unknown", not delisted)
                for r in rows
                if r["Code"]
            ]
        except (KeyError, TypeError):
            raise DownloadError(f"{path}: a field is missing") from None
        return pd.DataFrame(data, columns=["symbol", "name", "type", "active"])

    def get_bars(self, symbol: str, start: date) -> pd.DataFrame:
        """Daily prices, adjusted here for splits and dividends.

        The provider's own adjusted price is not used: for PSX it leaves many of them out.
        """
        path = f"eod/{symbol}.{EXCHANGE}"
        since = {"from": start.isoformat()}
        rows = self._get(path, **since, period="d")
        try:
            bars = pd.DataFrame(
                [{"symbol": symbol} | {c: r[c] for c in COLUMNS[1:]} for r in rows],
                columns=COLUMNS,
            )
            bars["date"] = pd.to_datetime(bars.date, format="%Y-%m-%d").astype("datetime64[ns]")
            prices = COLUMNS[2:7]
            bars[prices] = bars[prices].astype("float64")
            bars["volume"] = bars.volume.astype("float64").fillna(0).astype("int64")
        except (KeyError, TypeError, ValueError):
            raise DownloadError(f"{path}: a field is missing or is not a number") from None
        bars = bars.sort_values("date", ignore_index=True)
        if len(bars):
            splits = self._get(f"splits/{symbol}.{EXCHANGE}", **since)
            dividends = self._get(f"div/{symbol}.{EXCHANGE}", **since)
            try:
                bars["adjusted_close"] = bars.close * _adjustment(bars, splits, dividends)
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                raise DownloadError(f"{symbol}: unusable splits or dividends") from None
        return bars


def _adjustment(bars: pd.DataFrame, splits: list[dict], dividends: list[dict]) -> pd.Series:
    """What each close is multiplied by, so that splits and dividends are not price moves."""
    factor = pd.Series(1.0, index=bars.index)

    def apply(day: str, value: Callable[[float], float]) -> None:
        first = int(bars.date.searchsorted(pd.Timestamp(day)))  # the first price after the event
        if 0 < first < len(bars) and bars.close[first - 1] > 0:
            k = value(float(bars.close[first - 1]))
            if not 0 < k < float("inf"):
                raise ValueError
            factor.iloc[:first] *= k

    for s in splits:
        new, old = (float(x) for x in s["split"].split("/"))
        apply(s["date"], lambda _, k=old / new: k)
    for d in dividends:
        # The amount paid at that time, not the one restated after later splits.
        paid = float(d["unadjustedValue"] or d["value"])
        apply(d["date"], lambda close, paid=paid: 1 - paid / close)
    return factor
