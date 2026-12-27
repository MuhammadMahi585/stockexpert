"""Puts the saved EODHD dividends into the preview page: open data/preview.html.

The result stays in data/, which git ignores, because the data may not be shared.
Run from the main folder: jobs/model/.venv/Scripts/python tools/make-dividends.py
"""

import json
from datetime import date
from pathlib import Path

import pandas as pd

from stockexpert.dividends import rank_dividends, restate
from stockexpert.eodhd import EodhdClient
from stockexpert.quality import trading_days

SAVED = Path("data/eodhd")


class Saved(EodhdClient):
    """Reads the saved replies instead of asking EODHD again."""

    def _get(self, path: str, **_: str) -> list[dict]:
        kind, name = path.split("/")
        file = SAVED / f"{kind}-{name.removesuffix('.KAR')}.json"
        return json.loads(file.read_text(encoding="utf8")) if file.exists() else []


client = Saved("not used", http=object())
symbols = sorted(p.stem.removeprefix("eod-") for p in SAVED.glob("eod-*.json"))
bars = pd.concat([client.get_bars(s, date(2000, 1, 1)) for s in symbols], ignore_index=True)
paid = pd.concat(
    [restate(s, client._get(f"div/{s}.KAR"), client._get(f"splits/{s}.KAR")) for s in symbols],
    ignore_index=True,
)
listed = pd.DataFrame(json.loads((SAVED / "active.json").read_text(encoding="utf8")))
listed = listed.rename(columns={"Code": "symbol", "Name": "name", "Type": "type"})
listed = listed[listed.symbol.isin(symbols)]
day = trading_days(bars)[-1]
ranked = rank_dividends(bars, paid, listed, day).merge(listed[["symbol", "name"]], on="symbol")
ranked = ranked.merge(bars.loc[bars.date == day, ["symbol", "close"]], on="symbol")
data = {
    "date": day.strftime("%a %d %b %Y").replace(" 0", " "),
    "checked": len(symbols),
    "rows": json.loads(ranked.to_json(orient="records", double_precision=4)),
}
script = "window.REAL_DIVIDENDS=" + json.dumps(data).replace("</", "<\\/") + ";\n"
Path("data/dividends.js").write_text(script, encoding="utf8", newline="\n")

# The same page with the real numbers inside, for viewers that cannot load a second file.
page = Path("design/screens-v3.html").read_text(encoding="utf8")
page = page.replace('<script src="../data/dividends.js"></script>', f"<script>{script}</script>")
page = page.replace("url(login-background.webp)", "url(../design/login-background.webp)")
Path("data/preview.html").write_text(page, encoding="utf8", newline="\n")
print(f"{len(ranked)} shares written to data/preview.html, prices of {data['date']}")
