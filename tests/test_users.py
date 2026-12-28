from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from tonalweb import users as users_module
from tonalweb.app import create_app
from tonalweb.database import MySqlDatabase, SqliteDatabase
from tonalweb.session import COOKIE_NAME, SessionCodec
from tonalweb.usage import SCHEMA, UsageLog
from tonalweb.users import PRIVACY_VERSION, Users, clean_name

from test_app import SECRET, fake_tonal, sign_in  # noqa: F401  (fixtures and helpers)

EARLY, LATER = datetime(2026, 12, 20, tzinfo=timezone.utc), datetime(2026, 12, 28, tzinfo=timezone.utc)


def user_rows(database):
    with database.connect(SCHEMA) as db:
        return [dict(r) for r in db.execute("SELECT * FROM users ORDER BY first_login_at").fetchall()]


@pytest.fixture
def log(usage_database):
    return UsageLog(usage_database)


@pytest.fixture
def site(log):
    return TestClient(create_app(secret_key=SECRET, client_id="cid", usage=log), follow_redirects=False)


def session_of(site):
    return SessionCodec(SECRET).decode(site.cookies[COOKIE_NAME].strip('"'))


def save(site, name="Coach C", keep=True, **more):
    return site.post("/api/settings", json={"displayName": name, "saveLocalHistory": keep}, **more)


def test_a_new_person_gets_the_defaults_and_keeps_their_changes(log):
    users = Users(log)
    new = users.signed_in(" Me@Example.com", "Caleb", when=EARLY)
    assert (new.display_name, new.save_local_history, new.privacy_seen) == ("Caleb", True, PRIVACY_VERSION)
    users.save(new.email_hash, "Coach C", False)
    again = users.signed_in("me@example.com", "Caleb", when=LATER)
    assert (again.email_hash, again.display_name, again.save_local_history) == (new.email_hash, "Coach C", False)
    row, = user_rows(log.database)
    assert row["first_login_at"] == "2026-12-20T00:00:00+00:00" and row["last_login_at"] == "2026-12-28T00:00:00+00:00"
    assert "example" not in repr(row)


def test_people_already_in_the_log_keep_their_first_sign_in_and_see_the_notice(log):
    log.record("me@example.com", 5, when=EARLY)
    user = Users(log).signed_in("me@example.com", "Caleb", when=LATER)
    row, = user_rows(log.database)
    assert row["first_login_at"] == "2026-12-20T00:00:00+00:00" and user.privacy_seen == 0
    assert row["email_hash"] == user.email_hash and log.summary()["people"] == 1


def test_names_are_tidied():
    assert clean_name("  Coach\n\tC\x00 ") == "Coach C" and clean_name("") == ""
    for bad in ("x" * 41, None, 5):
        with pytest.raises(ValueError):
            clean_name(bad)


def test_settings_page_saves_and_the_site_follows(site, log, fake_tonal):
    sign_in(site)
    page = site.get("/settings").text
    assert 'value="Caleb"' in page and 'type="checkbox" checked' in page and "not on our" in page
    assert 'data-save-history="1"' in page
    assert save(site, " <b>C</b> ", False).json() == {"displayName": "<b>C</b>", "saveLocalHistory": False}
    page = site.get("/dashboard").text
    assert "Hi, &lt;b&gt;C&lt;/b&gt;." in page and 'data-save-history="0"' in page
    row, = user_rows(log.database)
    assert (row["display_name"], row["save_local_history"]) == ("<b>C</b>", 0)
    site.post("/logout")
    sign_in(site)
    assert "Hi, &lt;b&gt;C" in site.get("/dashboard").text    # still there next time
    assert save(site, "  ").json()["displayName"] == "Caleb"   # empty: back to Tonal's name


def test_settings_need_sign_in_json_same_origin_and_sense(site, fake_tonal):
    assert site.get("/settings").status_code == 303 and save(site).status_code == 401
    assert site.post("/api/privacy-notice-seen", json={}).status_code == 401
    sign_in(site)
    assert save(site, headers={"Origin": "https://evil.example"}).status_code == 403
    assert site.post("/api/settings", data={"displayName": "x"}).status_code == 415
    for body in ([], {"displayName": "x"}, {"displayName": "x" * 41, "saveLocalHistory": True},
                 {"saveLocalHistory": True}, {"displayName": "x", "saveLocalHistory": "no"}):
        assert site.post("/api/settings", json=body).status_code == 400
    assert site.post("/api/settings", content="{", headers={"Content-Type": "application/json"}).status_code == 400
    assert session_of(site).display_name == "Caleb"


def test_the_privacy_notice_shows_once_to_people_who_were_here_before(site, log, fake_tonal, monkeypatch):
    sign_in(site)
    assert 'id="privacy-notice"' not in site.get("/dashboard").text   # new here: nothing changed for them
    monkeypatch.setattr(users_module, "PRIVACY_VERSION", PRIVACY_VERSION + 1)
    monkeypatch.setattr("tonalweb.app.PRIVACY_VERSION", PRIVACY_VERSION + 1)
    sign_in(site)
    assert 'id="privacy-notice"' in site.get("/dashboard").text
    assert 'id="privacy-notice"' not in site.get("/privacy").text
    assert site.post("/api/privacy-notice-seen", json={}).status_code == 200
    assert 'id="privacy-notice"' not in site.get("/dashboard").text
    sign_in(site)
    assert 'id="privacy-notice"' not in site.get("/dashboard").text


@pytest.mark.parametrize("usage", ["none", "sqlite", "mysql"])
def test_signing_in_works_without_anywhere_to_keep_settings(usage, tmp_path, fake_tonal):
    log = None
    if usage == "sqlite":
        (tmp_path / "file").write_text("x")
        log = UsageLog(SqliteDatabase(tmp_path / "file" / "usage.sqlite3"))
    elif usage == "mysql":
        pytest.importorskip("pymysql")
        log = UsageLog(MySqlDatabase("mysql://u:p@127.0.0.1:1/d"))
    site = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=log), follow_redirects=False)
    assert sign_in(site).status_code == 303
    assert "Hi, Caleb." in site.get("/dashboard").text
    assert 'data-save-history=""' in site.get("/settings").text   # not known: save nothing, delete nothing
    assert save(site).status_code == 503


def test_cookies_from_before_settings_still_work():
    codec = SessionCodec(SECRET)
    import json
    import time
    old = codec._fernet.encrypt(json.dumps({"t": "tok", "u": "user-1", "n": "Caleb", "e": time.time() + 60}).encode()).decode()
    session = codec.decode(old)
    assert (session.name, session.email_hash, session.save_local_history, session.privacy_notice) == ("Caleb", None, None, False)


# --- Counting sessions, and databases from before that ---

def test_each_sign_in_is_counted(site, log, fake_tonal):
    for _ in range(3):
        sign_in(site)
    row, = user_rows(log.database)
    assert row["session_count"] == 3 == log.summary()["sign_ins"]
    site.get("/dashboard")
    save(site, "Coach C")
    row, = user_rows(log.database)
    assert (row["session_count"], row["display_name"]) == (3, "Coach C")   # only sign-ins count


def before_session_count(database):
    """A 0.3.1 database: "me" has a row with a chosen name, "you" and "them" are only in the log."""
    log = UsageLog(database)
    for email, when in (("me", EARLY), ("you", EARLY), ("me", LATER), ("you", LATER), ("them", LATER)):
        log.record(email + "@example.com", 5, when=when)
    me = Users(log).signed_in("me@example.com", "Caleb", when=LATER)
    Users(log).save(me.email_hash, "Coach C", False)
    with database.connect(SCHEMA) as db:
        db.execute("ALTER TABLE users DROP COLUMN session_count")
    if hasattr(database, "_ready"):
        database._ready.clear()   # as after a restart
    return log


def test_an_older_database_gets_everyone_and_their_counts_once(usage_database):
    log = before_session_count(usage_database)
    rows = {r["email_hash"]: r for r in user_rows(usage_database)}
    key = {email: log._hash(salt(log), email + "@example.com") for email in ("me", "you", "them")}
    assert {e: rows[k]["session_count"] for e, k in key.items()} == {"me": 2, "you": 2, "them": 1} and len(rows) == 3
    me, you = rows[key["me"]], rows[key["you"]]
    assert (me["display_name"], me["save_local_history"], me["privacy_seen"]) == ("Coach C", 0, 0)
    assert (you["display_name"], you["save_local_history"], you["privacy_seen"]) == ("", 1, 0)
    assert you["first_login_at"] == "2026-12-20T00:00:00+00:00" and you["last_login_at"] == "2026-12-28T00:00:00+00:00"

    # Their next sign-in fills in a blank name, and never replaces a chosen one.
    users = Users(log)
    user = users.signed_in("you@example.com", "Val")
    assert (user.display_name, user.save_local_history, user.privacy_seen) == ("Val", True, 0)
    assert users.signed_in("me@example.com", "Caleb").display_name == "Coach C"
    if hasattr(usage_database, "_ready"):
        usage_database._ready.clear()
    counts = {r["email_hash"]: r["session_count"] for r in user_rows(usage_database)}
    assert (counts[key["you"]], counts[key["me"]], counts[key["them"]]) == (3, 3, 1)   # not filled a second time


def salt(log):
    with log.database.connect(SCHEMA) as db:
        return log._salt(db)


def test_many_first_connections_at_once_add_the_column_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    database = SqliteDatabase(tmp_path / "usage.sqlite3")
    before_session_count(database)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: len(user_rows(database)), range(24)))
    assert results == [3] * 24


def test_copying_an_older_file_to_mysql_brings_everyone(mysql, tmp_path):
    from tonalweb import copydb
    before_session_count(SqliteDatabase(tmp_path / "usage.sqlite3"))
    copydb.copy_to_mysql(mysql, None, tmp_path / "usage.sqlite3")
    rows = user_rows(mysql)
    assert sorted((r["display_name"], r["session_count"]) for r in rows) == [("", 1), ("", 2), ("Coach C", 2)]
