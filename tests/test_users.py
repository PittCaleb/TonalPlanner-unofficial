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
