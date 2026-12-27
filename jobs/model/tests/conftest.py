import os
import uuid
from pathlib import Path

import psycopg
import pytest

MIGRATIONS = Path(__file__).parents[3] / "supabase" / "migrations"


@pytest.fixture(scope="session")
def database():
    """A new, empty database with our tables. It is dropped at the end."""
    server = os.environ.get("TEST_DATABASE_URL")
    if not server:
        if os.environ.get("CI"):
            pytest.fail("TEST_DATABASE_URL is missing, so database tests would be skipped")
        pytest.skip("TEST_DATABASE_URL is not set")
    name = f"stockexpert_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as c:
        c.execute(f"create database {name}")
    dsn = psycopg.conninfo.make_conninfo(server, dbname=name)
    with psycopg.connect(dsn) as c:
        c.execute((Path(__file__).parent / "supabase_parts.sql").read_text(encoding="utf8"))
        for file in sorted(MIGRATIONS.glob("*.sql")):
            c.execute(file.read_text(encoding="utf8"))
    yield dsn
    with psycopg.connect(server, autocommit=True) as c:
        c.execute(f"drop database {name} with (force)")


TABLES = """backtests daily_prices job_runs market_signals model_versions pick_results picks
mail_files plan_actions plan_states price_events price_updates ranking_runs rankings securities
share_page""".split()


@pytest.fixture
def dsn(database):
    """The same database, emptied before each test."""
    with psycopg.connect(database) as c:
        c.execute("set session_replication_role = replica")  # lets the test empty protected tables
        c.execute(f"truncate {', '.join(TABLES)} restart identity cascade")
    return database
