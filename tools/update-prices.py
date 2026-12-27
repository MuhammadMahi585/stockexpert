"""Asks EODHD for new closing prices within the free limit, then builds the share pages again.

The website runs this every half hour. By hand, from the main folder:
jobs/model/.venv/Scripts/python tools/update-prices.py

With DATABASE_URL in .env the prices are also kept in Supabase, where the daily job on GitHub
saves them. Without it, or when Supabase does not answer, they are kept only on this computer.
"""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from stockexpert.cloud import publish, update
from stockexpert.eodhd import EodhdClient
from stockexpert.refresh import Refresher
from stockexpert.store import Store

HOME = Path(__file__).resolve().parent.parent
DATA = HOME / "data"
LOCK = DATA / "update.lock"
PAGE = DATA / "preview.html"


def setting(name: str) -> str:
    """Read here and never printed."""
    if value := os.environ.get(name):
        return value
    env = HOME / ".env"
    for line in env.read_text(encoding="utf8").splitlines() if env.exists() else []:
        known, _, value = line.partition("=")
        if known.strip() == name:
            return value.strip().strip("\"'")
    return ""


def owned() -> list[str]:
    try:
        return list(json.loads((DATA / "watch.json").read_text(encoding="utf8")))
    except (OSError, ValueError):
        return []


def now() -> datetime:
    return datetime.now(UTC)


def refresh(client: EodhdClient) -> dict | None:
    folder = DATA / "eodhd"
    if address := setting("DATABASE_URL"):
        try:
            return update(Store(address), client, folder, now, owned())
        except psycopg.Error as error:
            # The full message can hold the address, so only the type is shown.
            print(f"Prices: Supabase could not be used ({type(error).__name__})")
    return Refresher(folder, client, now).run(owned())


def main() -> int:
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime > 1800:
        LOCK.unlink(missing_ok=True)  # left behind when the computer was switched off
    try:
        LOCK.open("x").close()
    except FileExistsError:
        return 0  # another update is running
    try:
        if not (secret := setting("EODHD_API_KEY")):
            print("Prices: the EODHD key is missing in .env")
        else:
            done = refresh(EodhdClient(secret))
            if done and (done["changed"] or done["problem"]):
                print(
                    f"Prices: {'new' if done['changed'] else 'no new'} prices. {done['problem']}"
                )
        newest = max(f.stat().st_mtime for f in (DATA / "eodhd").rglob("*-*.json"))
        if not PAGE.exists() or PAGE.stat().st_mtime < newest:
            subprocess.run(
                [sys.executable, HOME / "tools/make-preview.py"], cwd=HOME, check=True
            )
        if address := setting("DATABASE_URL"):
            try:
                publish(Store(address), PAGE)
            except psycopg.Error as error:
                print(f"Prices: the pages were not sent ({type(error).__name__})")
        return 0
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
