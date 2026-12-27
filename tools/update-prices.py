"""Asks EODHD for new closing prices within the free limit, then builds the share pages again.

The website runs this every half hour. By hand, from the main folder:
jobs/model/.venv/Scripts/python tools/update-prices.py
"""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from stockexpert.eodhd import EodhdClient
from stockexpert.refresh import Refresher

HOME = Path(__file__).resolve().parent.parent
DATA = HOME / "data"
LOCK = DATA / "update.lock"
PAGE = DATA / "preview.html"


def key() -> str:
    """Read here and never printed."""
    if value := os.environ.get("EODHD_API_KEY"):
        return value
    env = HOME / ".env"
    for line in env.read_text(encoding="utf8").splitlines() if env.exists() else []:
        name, _, value = line.partition("=")
        if name.strip() == "EODHD_API_KEY":
            return value.strip().strip("\"'")
    return ""


def owned() -> list[str]:
    try:
        return list(json.loads((DATA / "watch.json").read_text(encoding="utf8")))
    except (OSError, ValueError):
        return []


def main() -> int:
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime > 1800:
        LOCK.unlink(missing_ok=True)  # left behind when the computer was switched off
    try:
        LOCK.open("x").close()
    except FileExistsError:
        return 0  # another update is running
    try:
        if not (secret := key()):
            print("Prices: the EODHD key is missing in .env")
        else:
            client = EodhdClient(secret)
            done = Refresher(DATA / "eodhd", client, lambda: datetime.now(UTC)).run(
                owned()
            )
            if done["changed"] or done["problem"]:
                print(
                    f"Prices: {'new' if done['changed'] else 'no new'} prices. {done['problem']}"
                )
        newest = max(f.stat().st_mtime for f in (DATA / "eodhd").rglob("*-*.json"))
        if not PAGE.exists() or PAGE.stat().st_mtime < newest:
            subprocess.run(
                [sys.executable, HOME / "tools/make-preview.py"], cwd=HOME, check=True
            )
        return 0
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
