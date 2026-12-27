"""The full price history: one private file, used by the past-data tests."""

from datetime import date
from pathlib import Path

import httpx
import pandas as pd

from stockexpert.config import SETTINGS
from stockexpert.daily import BadData, download
from stockexpert.eodhd import EodhdClient
from stockexpert.quality import check_bars, clean, drop_unfinished

BUCKET = "prices"


def fetch(client: EodhdClient, start: date) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """All prices, all shares (also those that left the market) and warnings."""
    listed = pd.concat(
        [client.list_symbols(), client.list_symbols(delisted=True)], ignore_index=True
    ).drop_duplicates("symbol")
    ordinary = listed.symbol[listed.type == SETTINGS.ordinary_type]
    left = set(listed.symbol[~listed.active])
    bars, failed = download(client, sorted(ordinary), start, gone=left)
    bars, repaired = clean(bars[bars.date <= pd.Timestamp(date.today())])
    bars, _ = drop_unfinished(bars)
    quality = check_bars(bars, None)
    if errors := repaired.errors + quality.errors:
        raise BadData("; ".join(errors))
    missing = [f"not downloaded: {', '.join(failed)}"] if failed else []
    return bars, listed, missing + repaired.warnings + quality.warnings


def upload(file: Path, url: str, key: str, http: httpx.Client | None = None) -> None:
    http = http or httpx.Client(timeout=300)
    reply = http.post(
        f"{url.rstrip('/')}/storage/v1/object/{BUCKET}/{file.name}",
        content=file.read_bytes(),
        headers={"authorization": f"Bearer {key}", "apikey": key, "x-upsert": "true"},
    )
    if reply.status_code != 200:
        raise RuntimeError(f"upload failed: status {reply.status_code}")
