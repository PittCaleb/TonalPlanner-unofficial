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
        return db.execute("SELECT signed_in_at, user_hash, workouts FROM sign_ins ORDER BY id").fetchall()


def test_sign_in_is_logged_with_a_hash_and_workout_count_only(tmp_path, fake_tonal):
    path = tmp_path / "usage.sqlite3"
    client = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(path)), follow_redirects=False)
    assert sign_in(client).status_code == 303
    assert sign_in(client).status_code == 303

    logged = rows(path)
    assert len(logged) == 2
    when, user_hash, workouts = logged[0]
    assert workouts == 1234
    assert len(user_hash) == 16 and user_hash == logged[1][1]   # same person, same hash
    assert "user-1" not in user_hash
    assert datetime.fromisoformat(when).tzinfo is not None
    dump = "\n".join(sqlite3.connect(path).iterdump())
    assert "me@example.com" not in dump and PASSWORD not in dump and "user-1" not in dump and "Caleb" not in dump


def test_sign_in_is_logged_without_a_count_when_tonal_stats_fail(tmp_path, fake_tonal):
    fake_tonal.stats_error = requests.ConnectionError("down")
    path = tmp_path / "usage.sqlite3"
    client = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(path)), follow_redirects=False)
    assert sign_in(client).status_code == 303
    assert [r[2] for r in rows(path)] == [None]


def test_record_ignores_odd_counts_and_hashes_users_apart(tmp_path):
    path = tmp_path / "usage.sqlite3"
    log = UsageLog(path)
    log.record("user-1", "lots")
    log.record("user-2", True)
    log.record("", 3)
    assert [r[2] for r in rows(path)] == [None, None]
    assert rows(path)[0][1] != rows(path)[1][1]


def test_salt_is_kept_so_hashes_stay_stable_across_restarts(tmp_path):
    path = tmp_path / "usage.sqlite3"
    UsageLog(path).record("user-1", 5, when=datetime(2026, 12, 19, tzinfo=timezone.utc))
    UsageLog(path).record("user-1", 6)
    first, second = rows(path)
    assert first[0] == "2026-12-19T00:00:00+00:00"
    assert first[1] == second[1]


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
