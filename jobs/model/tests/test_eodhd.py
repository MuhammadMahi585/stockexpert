import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
import pytest

from stockexpert.eodhd import DownloadError, EodhdClient
from stockexpert.sample import COLUMNS

ROW = {
    "date": "2026-12-24",
    "open": 10,
    "high": 12,
    "low": 9,
    "close": 11,
    "adjusted_close": 10.5,
    "volume": 100,
}


def client(*replies):
    """Replies in order; the last one repeats. Returns the client and the requests it made.

    Splits and dividends are empty, and their requests are not counted.
    """
    calls = []

    def handler(request):
        if "/splits/" in request.url.path or "/div/" in request.url.path:
            return httpx.Response(200, json=[])
        calls.append(request)
        reply = replies[min(len(calls), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return EodhdClient("SECRET", http, wait=0), calls


BAD = {
    "html": (httpx.Response(200, text="<html>Sorry</html>"), 1),
    "error_object": (httpx.Response(200, json={"message": "x"}), 1),
    "limit": (httpx.Response(402, text="limit SECRET"), 1),
    "too_many": (httpx.Response(429), 3),
    "server": (httpx.Response(500), 3),
    "timeout": (httpx.ReadTimeout("api_token=SECRET"), 3),
    "missing_field": (httpx.Response(200, json=[{"date": "2026-12-24"}]), 1),
    "text_price": (httpx.Response(200, json=[ROW | {"close": "abc"}]), 1),
}


@pytest.mark.parametrize("name", BAD)
def test_bad_replies_are_errors_without_the_key(name):
    reply, expected_calls = BAD[name]
    c, calls = client(reply)
    with pytest.raises(DownloadError) as error:
        c.get_bars("OGDC", date(2026, 1, 1))
    assert "SECRET" not in str(error.value)
    assert error.value.__context__ is None or error.value.__suppress_context__
    assert len(calls) == expected_calls


def test_retries_then_succeeds():
    c, calls = client(httpx.Response(500), httpx.Response(500), httpx.Response(200, json=[ROW]))
    bars = c.get_bars("OGDC", date(2026, 1, 1))
    assert len(calls) == 3
    assert list(bars.columns) == COLUMNS
    assert bars.iloc[0][["symbol", "close", "adjusted_close"]].tolist() == ["OGDC", 11, 11]
    assert str(bars.date.dtype) == "datetime64[ns]"
    assert calls[0].url.path == "/api/eod/OGDC.KAR"
    assert calls[0].url.params["from"] == "2026-01-01"


def test_empty_history_is_allowed():
    c, _ = client(httpx.Response(200, json=[]))
    bars = c.get_bars("OGDC", date(2026, 1, 1))
    assert bars.empty and list(bars.columns) == COLUMNS


def test_list_symbols():
    rows = [{"Code": "OGDC", "Name": "Oil & Gas", "Type": "Common Stock"}]
    c, calls = client(httpx.Response(200, json=rows))
    assert c.list_symbols().to_dict("records") == [
        {"symbol": "OGDC", "name": "Oil & Gas", "type": "Common Stock", "active": True}
    ]
    assert "delisted" not in calls[0].url.params
    assert not c.list_symbols(delisted=True).active.any()
    assert calls[1].url.params["delisted"] == "1"


def test_empty_symbol_list_is_an_error():
    c, _ = client(httpx.Response(200, json=[]))
    with pytest.raises(DownloadError):
        c.list_symbols()


def test_missing_name_and_type_do_not_stop_the_list():
    rows = [
        {"Code": "OGDC", "Name": None, "Type": None},
        {"Code": None, "Name": "x", "Type": "y"},
    ]
    c, _ = client(httpx.Response(200, json=rows))
    assert c.list_symbols().to_dict("records") == [
        {"symbol": "OGDC", "name": "OGDC", "type": "Unknown", "active": True}
    ]


def test_error_keeps_the_status():
    c, _ = client(httpx.Response(404))
    with pytest.raises(DownloadError) as error:
        c.get_bars("OGDC", date(2026, 1, 1))
    assert error.value.status == 404


# ---- splits and dividends: the provider's own adjusted price often leaves them out
def history(closes, splits=(), dividends=()):
    """Bars for days 1, 2, 3... of June 2026."""
    rows = [
        ROW | {"date": f"2026-06-{i + 1:02d}", "close": c, "adjusted_close": c}
        for i, c in enumerate(closes)
    ]
    replies = {"eod": rows, "splits": splits, "div": dividends}

    def handler(request):
        reply = replies[request.url.path.split("/")[2]]
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=list(reply))

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return EodhdClient("SECRET", http, wait=0).get_bars("X", date(2026, 6, 1))


def dividend(day, value, unadjusted):
    return {"date": f"2026-06-{day:02d}", "value": value, "unadjustedValue": unadjusted}


def test_split_changes_every_earlier_price():
    bars = history([125.34, 125.34, 64.69], [{"date": "2026-06-03", "split": "2.000000/1.000000"}])
    assert bars.adjusted_close.tolist() == pytest.approx([62.67, 62.67, 64.69])
    assert bars.close.tolist() == [125.34, 125.34, 64.69]


def test_dividend_changes_every_earlier_price():
    bars = history([230, 228.42, 190], dividends=[dividend(3, 35, 35)])
    k = 1 - 35 / 228.42
    assert bars.adjusted_close.tolist() == pytest.approx([230 * k, 228.42 * k, 190])


def test_dividend_before_a_split_uses_the_amount_paid_then():
    bars = history(
        [100, 95, 47.5],
        [{"date": "2026-06-03", "split": "2/1"}],
        [dividend(2, 2.5, 5)],
    )
    assert bars.adjusted_close.tolist() == pytest.approx([47.5, 47.5, 47.5])


def test_event_on_a_day_without_a_price_counts_from_the_next_price():
    bars = history([100, 50], [{"date": "2026-06-01", "split": "3/1"}])
    assert bars.adjusted_close.tolist() == [100, 50]
    bars = history([100, 50], [{"date": "2026-06-09", "split": "2/1"}])
    assert bars.adjusted_close.tolist() == [100, 50]


@pytest.mark.parametrize(
    "splits, dividends",
    [
        ([{"date": "2026-06-02", "split": "0/1"}], []),
        ([{"date": "2026-06-02", "split": "two"}], []),
        ([], [dividend(2, 500, 500)]),
        (httpx.Response(403), []),
        ([], httpx.Response(403)),
    ],
)
def test_unusable_splits_or_dividends_are_an_error(splits, dividends):
    with pytest.raises(DownloadError) as error:
        history([100, 50], splits, dividends)
    assert "SECRET" not in str(error.value)


def test_requests_from_all_threads_stay_under_the_limit():
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=[])))
    c = EodhdClient("SECRET", http, wait=0, per_minute=1200)  # one every 0.05 seconds
    started = time.monotonic()
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: c.get_bars("X", date(2026, 6, 1)), range(11)))
    assert time.monotonic() - started >= 0.49
