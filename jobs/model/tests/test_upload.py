import httpx
import pytest

from stockexpert.history import upload


def test_upload_replaces_the_private_file(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    file = tmp_path / "history.parquet"
    file.write_bytes(b"abc")
    http = httpx.Client(transport=httpx.MockTransport(handler))
    upload(file, "https://x.supabase.co", "SECRET", http)
    assert str(seen[0].url) == "https://x.supabase.co/storage/v1/object/prices/history.parquet"
    assert seen[0].headers["x-upsert"] == "true"
    assert seen[0].headers["authorization"] == "Bearer SECRET"
    assert seen[0].content == b"abc"


def test_failed_upload_is_an_error_without_the_key(tmp_path):
    file = tmp_path / "history.parquet"
    file.write_bytes(b"abc")
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403, text="SECRET")))
    with pytest.raises(RuntimeError, match="status 403") as error:
        upload(file, "https://x.supabase.co", "SECRET", http)
    assert "SECRET" not in str(error.value)
