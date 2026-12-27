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
    """Replies in order; the last one repeats. Returns the client and the requests it made."""
    calls = []

    def handler(request):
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
    assert bars.iloc[0][["symbol", "close", "adjusted_close"]].tolist() == ["OGDC", 11, 10.5]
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
