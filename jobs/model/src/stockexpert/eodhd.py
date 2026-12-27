"""The only file that contacts EODHD. Errors never contain the key or a full address."""

import time
from datetime import date

import httpx
import pandas as pd

from stockexpert.sample import COLUMNS

BASE = "https://eodhd.com/api"
EXCHANGE = "KAR"
ATTEMPTS = 3


class DownloadError(Exception):
    """A download failed or the reply was not usable."""


class EodhdClient:
    def __init__(
        self, api_key: str, http: httpx.Client | None = None, base: str = BASE, wait: float = 2.0
    ):
        self._key = api_key
        self._http = http or httpx.Client(timeout=30)
        self._base = base
        self._wait = wait

    def _get(self, path: str, **params: str) -> list[dict]:
        params |= {"fmt": "json", "api_token": self._key}
        problem = ""
        for attempt in range(ATTEMPTS):
            if attempt:
                time.sleep(self._wait * attempt)
            try:
                reply = self._http.get(f"{self._base}/{path}", params=params)
            except httpx.TransportError as error:
                # The original message can hold the address, so only its type is kept.
                problem = type(error).__name__
                continue
            if reply.status_code == 200:
                return self._rows(path, reply)
            problem = f"status {reply.status_code}"
            if reply.status_code != 429 and reply.status_code < 500:
                break
        raise DownloadError(f"{path}: {problem}")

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
            data = [(r["Code"], r["Name"], r["Type"], not delisted) for r in rows]
        except (KeyError, TypeError):
            raise DownloadError(f"{path}: a field is missing") from None
        return pd.DataFrame(data, columns=["symbol", "name", "type", "active"])

    def get_bars(self, symbol: str, start: date) -> pd.DataFrame:
        path = f"eod/{symbol}.{EXCHANGE}"
        rows = self._get(path, **{"from": start.isoformat(), "period": "d"})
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
        return bars.sort_values("date", ignore_index=True)
