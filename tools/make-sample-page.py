"""Builds the share pages with a made-up market, for pictures in the documents.

No real price, company or portfolio is used, so the pictures may be saved in the project.
Run from the main folder: jobs/model/.venv/Scripts/python tools/make-sample-page.py FOLDER
"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from stockexpert.sample import make_bars

HOME = Path(__file__).resolve().parent.parent
FIRST = ["Blue River", "Northern Star", "Green Valley", "Silver Peak", "Golden Field", "Red Hill",
         "White Dune", "Clear Lake"]  # fmt: skip
KINDS = [("Cement", "Cement"), ("Bank", "Banks"), ("Power", "Power"), ("Textiles", "Textile"),
         ("Foods", "Food"), ("Fertilizer", "Fertilizer")]  # fmt: skip
NEWS = [
    ("pk", 0.3, "Sample headline: central bank keeps its interest rate unchanged"),
    ("w", 0.8, "Sample headline: oil price falls for a third day"),
    ("pk", 1.5, "Sample headline: textile exports rise for a fourth month"),
    ("pk", 3, "Sample headline: new road budget approved"),
    ("w", 5, "Sample headline: Asian markets end higher"),
    ("pk", 8, "Sample headline: rupee steady against the dollar"),
]


def main(folder: Path) -> None:
    saved = folder / "data/eodhd"
    saved.mkdir(parents=True, exist_ok=True)
    (folder / "design").mkdir(exist_ok=True)
    for name in ("screens-v3.html", "plan.js"):
        shutil.copy(HOME / "design" / name, folder / "design")

    n = len(FIRST) * len(KINDS)
    random = np.random.default_rng(5)
    drift = {f"S{i:03d}": float(x) for i, x in enumerate(random.normal(0.0012, 0.0012, n))}
    bars = make_bars(n, 247, seed=11, drift=drift)
    days = pd.bdate_range(end="2026-12-24", periods=247)
    bars["date"] = np.tile(days.strftime("%Y-%m-%d"), n)
    listed, sectors, halal = [], ["symbol,sector"], {}
    for i, (symbol, own) in enumerate(bars.groupby("symbol")):
        kind, sector = KINDS[i % len(KINDS)]
        listed.append({"Code": symbol, "Name": f"{FIRST[i // len(KINDS)]} {kind}",
                       "Type": "Common Stock"})  # fmt: skip
        sectors.append(f"{symbol},{sector}")
        yes = sector != "Banks" and i % 7 != 3
        ratios = [round(float(x), 1) for x in random.uniform([3, 2, 0.2], [30, 25, 4.5])]
        halal[symbol] = {"s": "yes" if yes else "no", "stars": 3 + i % 3 if yes else 0}
        if yes:
            halal[symbol]["ratios"] = ratios
        rows = own.drop(columns="symbol").round(2).to_dict("records")
        (saved / f"eod-{symbol}.json").write_text(json.dumps(rows), encoding="utf8")
        paid = [] if i % 4 == 0 else [
            {"date": days[k].strftime("%Y-%m-%d"), "value": (v := round(rows[k]["close"] * 0.02, 2)),
             "unadjustedValue": v} for k in (60, 125, 190, 245)[: 1 + i % 4]
        ]  # fmt: skip
        (saved / f"div-{symbol}.json").write_text(json.dumps(paid), encoding="utf8")
    (saved / "active.json").write_text(json.dumps(listed), encoding="utf8")
    (folder / "data/sectors.csv").write_text("\n".join(sectors), encoding="utf8")
    notice = {"notice": "Sample", "from": "December 01, 2026", "accounts": "June 2026",
              "rows": halal}  # fmt: skip
    (folder / "data/shariah.json").write_text(json.dumps(notice), encoding="utf8")
    subprocess.run([sys.executable, HOME / "tools/make-preview.py"], cwd=folder, check=True)

    # Real headlines are replaced, and a made-up person is signed in.
    file = folder / "data/preview.html"
    before, rest = file.read_text(encoding="utf8").split("window.REAL_SHARES=", 1)
    data, after = rest.split(";\n", 1)
    real, now = json.loads(data), time.time() * 1000
    real["news"] = [{"r": r, "s": "Sample news", "t": t, "u": "https://example.com/", "at": now - h * 36e5}
                    for r, h, t in NEWS]  # fmt: skip
    ranked = sorted((x for x in real["rows"] if "h1" in x), key=lambda x: x["h1"]["rank"])
    own = [(ranked[2], 45, 0.86, "long"), (ranked[9], 60, 0.93, "short"),
           (ranked[17], 90, 0.9, "long"), (ranked[-6], 80, 1.1, "short"),
           (ranked[24], 40, 1.03, "long")]  # fmt: skip
    shares = [{"sym": s["sym"], "q": q, "avg": round(s["price"] * k, 2),
               "hi": round(s["price"] * max(k, 1.02), 2), "d": 9, "p": p, "on": s["on"]}
              for s, q, k, p in own]  # fmt: skip
    who = {"id": "sample", "shares": shares, "plan": {"budget": 60000, "sharia": True}, "mail": False}
    page = before + "window.REAL_SHARES=" + json.dumps(real).replace("<", "\\u003c") + ";\n" + after
    page = page.replace("<script", f"<script>window.ACCOUNT={json.dumps(who)}</script><script", 1)
    page = page.replace('href="#signin">Sign out', 'href="/">My account')
    file.write_text(page, encoding="utf8", newline="\n")
    (folder / "data/news.json").write_text(json.dumps(real["news"]), encoding="utf8")


main(Path(sys.argv[1]).resolve())
