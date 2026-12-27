"""Reading the closing file that the owner downloads from PSX."""

import io
import zipfile
from datetime import date

import pandas as pd
import pytest
from test_daily import MemoryStore

from stockexpert.daily import BadData, run_daily
from stockexpert.eodhd import DownloadError
from stockexpert.psx import PsxFiles, read_file
from stockexpert.quality import trading_days
from stockexpert.sample import make_bars, make_securities

BARS = make_bars(n_symbols=25, n_days=330)
DAYS = trading_days(BARS)
SHARES = make_securities(25).drop(columns="sector")
LINE = "24DEC2026|OGDC|0820|Oil & Gas Dev.|279.0|281.5|277.1|280.0|1500000|279.12|||"


def lines(day, previous=None, bars=BARS):
    """A PSX file for one day of the sample prices."""
    today = bars[bars.date == day].set_index("symbol")
    before = bars[bars.date < day].groupby("symbol").close.last()
    before = before.to_dict() | (previous or {})
    return "\n".join(
        f"{day:%d%b%Y}|{s}|08{i % 6 + 1:02d}|{s} Ltd|{r.open}|{r.high}|{r.low}|{r.close}"
        f"|{r.volume}|{before[s]}|||".upper()
        for i, (s, r) in enumerate(today.iterrows())
    )


@pytest.fixture
def folder(tmp_path):
    return tmp_path


def zipped(text, name="closing11.lis"):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr(name, text)
    return data.getvalue()


def source(folder, days, history_to, **changes):
    """Files for `days` on top of a history that ends at `history_to`."""
    for d in days:
        (folder / f"{d.date()}.Z").write_bytes(zipped(changes.get(f"d{d.date()}", lines(d))))
    return PsxFiles(folder, BARS[BARS.date <= history_to], SHARES)


@pytest.mark.parametrize("make", [zipped, lambda t: t.encode()])
def test_reads_a_zip_or_plain_file(folder, make):
    file = folder / "x.Z"
    file.write_bytes(make(LINE + "\r\n24DEC2026|OGDC-JAN|40|Future|1|1|1|1|5|1|||\n\n"))
    row = read_file(file).to_dict("records")
    assert row == [
        {"symbol": "OGDC", "sector": "0820", "name": "Oil & Gas Dev.",
         "date": pd.Timestamp("2026-12-24"), "open": 279.0, "high": 281.5, "low": 277.1,
         "close": 280.0, "volume": 1500000, "previous": 279.12}
    ]  # fmt: skip


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<html>Not found</html>",
        b"PK\x03\x04broken",
        b"\x1f\x9d\x90old compression",
        LINE.replace("280.0", "abc").encode(),
        (LINE + "\n" + LINE.replace("24DEC", "23DEC").replace("OGDC", "PPL")).encode(),
        b"24DEC2026|OGDC|0820|Oil|281.5|277.1|1500000|280.0|9|279.12|||",
        zipped(""),
    ],
)
def test_wrong_files_are_refused_by_name(folder, content):
    file = folder / "bad.Z"
    file.write_bytes(content)
    with pytest.raises(BadData, match="bad.Z"):
        read_file(file)


def test_history_and_files_join_without_a_seam(folder):
    client = source(folder, DAYS[-3:], DAYS[-4])
    for s in ("S000", "S007"):
        got = client.get_bars(s, date(2000, 1, 1))
        want = BARS[BARS.symbol == s].reset_index(drop=True)
        pd.testing.assert_frame_equal(
            got.drop(columns="adjusted_close"), want.drop(columns="adjusted_close")
        )
        ratio = got.adjusted_close / want.adjusted_close
        assert ratio.tolist() == pytest.approx([ratio.iloc[0]] * len(ratio))
    assert client.get_bars("S000", DAYS[-2].date()).date.min() == DAYS[-2]


def test_days_already_in_the_history_are_not_used_twice(folder):
    client = source(folder, DAYS[-4:], DAYS[-3])
    assert not client.get_bars("S001", date(2000, 1, 1)).date.duplicated().any()


def test_dividend_is_seen_in_the_previous_price(folder):
    last, day = DAYS[-2], DAYS[-1]
    close = BARS[(BARS.symbol == "S003") & (BARS.date == last)].close.iloc[0]
    changes = {f"d{day.date()}": lines(day, {"S003": round(close * 0.95, 4)})}
    plain = source(folder, [day], last).get_bars("S003", date(2000, 1, 1))
    paid = source(folder, [day], last, **changes).get_bars("S003", date(2000, 1, 1))
    ratio = paid.adjusted_close / plain.adjusted_close
    assert ratio.iloc[:-1].tolist() == pytest.approx([0.95] * (len(ratio) - 1), rel=1e-4)
    assert ratio.iloc[-1] == 1


def test_symbol_marked_ex_dividend_is_the_same_share(folder):
    day = DAYS[-1]
    text = lines(day).replace("|S004|", "|S004XD|")
    client = source(folder, [day], DAYS[-2], **{f"d{day.date()}": text})
    assert client.get_bars("S004", date(2000, 1, 1)).date.max() == day
    assert "S004XD" not in set(client.list_symbols().symbol)


def test_missing_file_is_noticed(folder):
    with pytest.raises(BadData, match=f"{DAYS[-4].date()}.*{DAYS[-1].date()}"):
        source(folder, [DAYS[-1]], DAYS[-4])


def halved(day):
    """S005 opens and closes at half its price, and PSX's previous price says nothing."""
    bars = BARS.copy()
    own = (bars.symbol == "S005") & (bars.date == day)
    bars.loc[own, ["open", "high", "low", "close"]] /= 2
    return lines(day, bars=bars)


def test_unexplained_jump_stops_that_share_until_the_owner_explains_it(folder):
    day = DAYS[-1]
    changes = {f"d{day.date()}": halved(day)}
    client = source(folder, [day], DAYS[-2], **changes)
    with pytest.raises(DownloadError, match="S005.*changes.csv"):
        client.get_bars("S005", date(2000, 1, 1))
    assert len(client.get_bars("S006", date(2000, 1, 1)))
    (folder / "changes.csv").write_text(f"symbol,date,split,dividend\nS005,{day.date()},2,\n")
    bars = source(folder, [day], DAYS[-2], **changes).get_bars("S005", date(2000, 1, 1))
    assert abs(bars.adjusted_close.iloc[-1] / bars.adjusted_close.iloc[-2] - 1) < 0.1


def test_changes_file_with_mistakes_is_refused(folder):
    (folder / "changes.csv").write_text("symbol,date,split,dividend\nS005,soon,2,\n")
    with pytest.raises(BadData, match="changes.csv"):
        source(folder, [DAYS[-1]], DAYS[-2])


def test_share_list_and_sectors(folder):
    day = DAYS[-1]
    text = lines(day) + f"\n{day:%d%b%Y}|NEWCO|0807|New Bank|10|11|9|10|500|10|||".upper()
    client = source(folder, [day], DAYS[-2], **{f"d{day.date()}": text})
    listed = client.list_symbols().set_index("symbol")
    assert listed.type["S000"] == "Common Stock" and listed.type["NEWCO"] == "Unknown"
    assert client.sectors()["NEWCO"] == "Commercial Banks"
    assert client.sectors()["S000"] == "Automobile Assembler"


def test_no_files_is_explained(folder):
    with pytest.raises(BadData, match="Market Summary"):
        source(folder, [], DAYS[-2])


def test_daily_job_runs_from_files(folder):
    store = MemoryStore()
    client = source(folder, DAYS[-2:], DAYS[-3])
    assert run_daily(client, store, DAYS[-1].date(), "v1") == "published"
    assert run_daily(client, store, DAYS[-1].date(), "v1") == "already_done"
