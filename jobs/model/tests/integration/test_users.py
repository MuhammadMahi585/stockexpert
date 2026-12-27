"""Accounts are invited only, and nobody can reach another person's data."""

import psycopg
import pytest


@pytest.fixture
def people(dsn):
    with psycopg.connect(dsn) as c:
        c.execute("delete from auth.users")
        c.execute("delete from invited_emails")
        c.execute("insert into invited_emails values ('a@example.com'), ('b@example.com')")
        return [
            c.execute("insert into auth.users (email) values (%s) returning id", (e,)).fetchone()[0]
            for e in ("a@example.com", "B@Example.com")
        ]


def as_user(dsn, sql, person=None):
    with psycopg.connect(dsn) as c:
        c.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(person or ""),))
        c.execute(f"set local role {'authenticated' if person else 'anon'}")
        done = c.execute(sql)
        return done.fetchall() if done.description else done.rowcount


@pytest.mark.parametrize("email", ["c@example.com", "", None, "a@example.com.evil.com"])
def test_only_invited_emails_get_an_account(dsn, people, email):
    with psycopg.connect(dsn) as c, pytest.raises(psycopg.errors.RaiseException):
        c.execute("insert into auth.users (email) values (%s)", (email,))


def test_each_person_sees_and_changes_only_their_own_row(dsn, people):
    a, b = people
    assert as_user(dsn, "select id from profiles", a) == [(a,)]
    assert as_user(dsn, "update profiles set display_name = 'x'", a) == 1
    assert as_user(dsn, f"update profiles set display_name = 'x' where id = '{b}'", a) == 0
    assert as_user(dsn, "select display_name from profiles", b) == [("",)]


@pytest.mark.parametrize(
    "sql",
    [
        "update profiles set id = gen_random_uuid()",
        "update profiles set created_at = now()",
        "insert into profiles (id) values (gen_random_uuid())",
        "delete from profiles",
        "select * from invited_emails",
        "insert into invited_emails values ('evil@example.com')",
        "select * from daily_prices",
        "select * from rankings",
        "delete from picks",
        "select new_user()",
    ],
)
def test_signed_in_people_cannot_do_more(dsn, people, sql):
    with pytest.raises(psycopg.Error):
        as_user(dsn, sql, people[0])


@pytest.mark.parametrize("table", ["profiles", "invited_emails", "securities", "plan_states"])
def test_visitors_can_read_nothing(dsn, people, table):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        as_user(dsn, f"select * from {table}")


def test_deleting_an_account_removes_its_data(dsn, people):
    with psycopg.connect(dsn) as c:
        c.execute("delete from auth.users where id = %s", (people[0],))
        assert c.execute("select id from profiles").fetchall() == [(people[1],)]


def test_a_portfolio_can_be_changed_only_by_its_owner(dsn, people):
    as_user(dsn, 'update profiles set shares = \'[{"sym": "HBL"}]\'', people[0])
    with psycopg.connect(dsn) as c:
        saved = dict(c.execute("select id, shares from profiles").fetchall())
    assert saved == {people[0]: [{"sym": "HBL"}], people[1]: []}


def test_a_portfolio_must_be_a_list_of_normal_size(dsn, people):
    for bad in ("'{}'", "to_jsonb(array(select md5(i::text) from generate_series(1, 2000) i))"):
        with pytest.raises(psycopg.errors.CheckViolation):
            as_user(dsn, f"update profiles set shares = {bad}", people[0])


def test_a_buying_plan_is_private_and_small(dsn, people):
    as_user(dsn, "update profiles set buying_plan = '{\"budget\": 5}'", people[0])
    assert as_user(dsn, "select buying_plan from profiles", people[1]) == [({},)]
    for bad in ("'[]'", "jsonb_build_object('a', repeat(md5('x'), 5000) || random())"):
        with pytest.raises(psycopg.errors.CheckViolation):
            as_user(dsn, f"update profiles set buying_plan = {bad}", people[0])
