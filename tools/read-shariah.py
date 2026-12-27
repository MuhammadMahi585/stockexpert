"""Reads the text of PSX's KMI All Share notice into data/shariah.json.

PSX publishes a new notice about twice a year. Open it by hand on psx.com.pk, save its text
with one line per table row and " | " between columns, then run:
    python tools/read-shariah.py notice.txt
Nothing is saved unless the number of compliant companies equals the number in the notice.
A company without recent accounts gets no opinion from PSX, so it is "unk" (not known).
"""

import json
import re
import sys
from pathlib import Path

ROW = re.compile(r"^(?:\d+ \| )?\d+ \| ([A-Z0-9]+) \| (.+)$")
STATUS = re.compile(r"(Non-Compliant|Compliant|NC by nature)")


def read(text: str) -> dict:
    notice = re.search(r"(PSX/N-\d+) \| (\w+ \d+, \d{4})", text)
    total = re.search(r"comprise\s*\|?\s*(\d+) constituent|consist of (\d+) companies", text)
    accounts = re.search(r"PERIOD ENDED (\w+ \d{4})", text)
    start = re.search(r"take effect from \w+, (\w+ \d+,\s+\d{4})", text)
    if not (notice and total and accounts and start):
        raise SystemExit("This does not look like the notice. Nothing was saved.")
    # Funds are listed at the end and are not part of the index.
    lines, found = text[accounts.end() :].split("EXCHANGE TRADED FUNDS")[0].splitlines(), {}
    for i, line in enumerate(lines):
        row = ROW.match(line)
        if not row:
            continue
        cells = row[2].split(" | ")
        percents = [c for c in cells if re.fullmatch(r"-?\(?[\d.,]+%\)?", c)]
        words = [c for c in cells[1:] if STATUS.fullmatch(c)]
        # A footnote number can push the status onto the next line.
        if len(words) < 2 and i + 1 < len(lines) and STATUS.fullmatch(lines[i + 1].strip()):
            words.append(lines[i + 1].strip())
        rated = len(cells) > 3 or len(words) > 1
        if not words:
            continue
        stars = next((c.count("★") for c in cells if "★" in c), 0)
        status = "unk" if not rated else "yes" if words[-1] == "Compliant" else "no"
        one = {"s": status, "stars": stars}
        if len(percents) >= 3:
            one["ratios"] = [float(p.strip("()%").replace(",", "")) for p in percents[:3]]
        if row[1] in found and found[row[1]]["s"] == one["s"]:
            continue  # property trusts are listed a second time at the end
        if row[1] in found:
            raise SystemExit(
                f"{row[1]} is in the list twice with different answers. Nothing was saved."
            )
        found[row[1]] = one
    want = int(total[1] or total[2])
    have = sum(v["s"] == "yes" for v in found.values())
    return {"notice": notice[1], "from": " ".join(start[1].split()), "accounts": accounts[1],
            "want": want, "have": have, "rows": found}  # fmt: skip


if __name__ == "__main__":
    out = read(Path(sys.argv[1]).read_text(encoding="utf8"))
    want, have = out.pop("want"), out.pop("have")
    print(f"{out['notice']}: {len(out['rows'])} companies, {have} compliant, notice says {want}")
    if want != have:
        raise SystemExit("The numbers do not match. Nothing was saved.")
    Path("data/shariah.json").write_text(json.dumps(out), encoding="utf8")
