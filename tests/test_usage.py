import sqlite3

import requests
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from tonalweb.app import create_app
from tonalweb.usage import UsageLog, default_usage_path

from test_app import PASSWORD, SECRET, sign_in  # noqa: F401  (fixtures and helpers)
from test_app import fake_tonal  # noqa: F401


def rows(path):
    with sqlite3.connect(path) as db:
        return db.execute("SELECT signed_in_at, email, workouts FROM sign_ins ORDER BY id").fetchall()


def test_sign_in_is_logged_with_email_and_workout_count_only(tmp_path, fake_tonal):
    path = tmp_path / "usage.sqlite3"
    client = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(path)), follow_redirects=False)
    assert sign_in(client).status_code == 303
    client.post("/login", data={"email": "  Me@Example.com ", "password": PASSWORD})

    logged = rows(path)
    assert [(r[1], r[2]) for r in logged] == [("me@example.com", 1234), ("me@example.com", 1234)]
    assert datetime.fromisoformat(logged[0][0]).tzinfo is not None
    dump = "\n".join(sqlite3.connect(path).iterdump())
    assert PASSWORD not in dump and "id-token-abc" not in dump and "Caleb" not in dump
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_sign_in_is_logged_without_a_count_when_tonal_stats_fail(tmp_path, fake_tonal):
    fake_tonal.stats_error = requests.ConnectionError("down")
    path = tmp_path / "usage.sqlite3"
    client = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(path)), follow_redirects=False)
    assert sign_in(client).status_code == 303
    assert [r[2] for r in rows(path)] == [None]


def test_record_ignores_odd_counts_and_blank_emails(tmp_path):
    path = tmp_path / "usage.sqlite3"
    log = UsageLog(path)
    log.record("a@example.com", "lots", when=datetime(2026, 12, 19, tzinfo=timezone.utc))
    log.record("b@example.com", True)
    log.record("  ", 3)
    assert rows(path) == [("2026-12-19T00:00:00+00:00", "a@example.com", None), (rows(path)[1][0], "b@example.com", None)]


def test_a_broken_log_never_stops_sign_in(tmp_path, fake_tonal):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")
    client = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(blocker / "usage.sqlite3")),
                        follow_redirects=False)
    assert sign_in(client).status_code == 303


def test_usage_path_can_be_moved_or_turned_off(monkeypatch, tmp_path):
    monkeypatch.setenv("TONALWEB_DATA_DIR", "off")
    assert default_usage_path() is None
    monkeypatch.setenv("TONALWEB_DATA_DIR", str(tmp_path))
    assert default_usage_path() == tmp_path / "usage.sqlite3"
    monkeypatch.delenv("TONALWEB_DATA_DIR")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert default_usage_path() == tmp_path / "xdg" / "tonalweb" / "usage.sqlite3"
