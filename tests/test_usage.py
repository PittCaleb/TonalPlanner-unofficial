import sqlite3

import requests
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from tonalweb.app import create_app
from tonalweb.database import as_database
from tonalweb.usage import SCHEMA, UsageLog, default_usage_path

from test_app import PASSWORD, SECRET, sign_in  # noqa: F401  (fixtures and helpers)
from test_app import fake_tonal  # noqa: F401


def rows(database):
    with as_database(database).connect(SCHEMA) as db:
        found = db.execute("SELECT signed_in_at, email_hash, workouts FROM sign_ins ORDER BY id").fetchall()
        return [(r["signed_in_at"], r["email_hash"], r["workouts"]) for r in found]


def test_sign_in_is_logged_with_a_hashed_email_and_workout_count_only(tmp_path, fake_tonal):
    path = tmp_path / "usage.sqlite3"
    client = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(path)), follow_redirects=False)
    assert sign_in(client).status_code == 303
    client.post("/login", data={"email": "  Me@Example.com ", "password": PASSWORD})

    logged = rows(path)
    assert len(logged) == 2 and [r[2] for r in logged] == [1234, 1234]
    assert len(logged[0][1]) == 32 and logged[0][1] == logged[1][1]   # same person, same hash
    assert datetime.fromisoformat(logged[0][0]).tzinfo is not None
    # The display name is kept, in the users table; the log itself has none of these.
    dump = "\n".join(sqlite3.connect(path).iterdump()).lower()
    for secret in ("me@example.com", "example", PASSWORD, "id-token-abc", "user-1"):
        assert secret.lower() not in dump
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_sign_in_is_logged_without_a_count_when_tonal_stats_fail(usage_database, fake_tonal):
    fake_tonal.stats_error = requests.ConnectionError("down")
    path = usage_database
    client = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(path)), follow_redirects=False)
    assert sign_in(client).status_code == 303
    assert [r[2] for r in rows(path)] == [None]


def test_record_ignores_odd_counts_and_blank_emails(usage_database):
    path = usage_database
    log = UsageLog(path)
    log.record("a@example.com", "lots", when=datetime(2026, 12, 19, tzinfo=timezone.utc))
    log.record("b@example.com", True)
    log.record("  ", 3)
    logged = rows(path)
    assert [r[2] for r in logged] == [None, None] and logged[0][0] == "2026-12-19T00:00:00+00:00"
    assert logged[0][1] != logged[1][1]


def test_salt_is_kept_so_hashes_stay_stable_across_restarts_but_differ_between_logs(tmp_path):
    UsageLog(tmp_path / "a.sqlite3").record("me@example.com", 5)
    UsageLog(tmp_path / "a.sqlite3").record("ME@example.com", 6)
    UsageLog(tmp_path / "b.sqlite3").record("me@example.com", 5)
    first, second = rows(tmp_path / "a.sqlite3")
    assert first[1] == second[1] != rows(tmp_path / "b.sqlite3")[0][1]


def test_check_finds_an_email_and_summary_counts_people(tmp_path, capsys):
    from tonalweb.usage import main
    path = tmp_path / "usage.sqlite3"
    log = UsageLog(path)
    log.record("me@example.com", 5, when=datetime(2026, 12, 1, tzinfo=timezone.utc))
    log.record("me@example.com", 9, when=datetime(2026, 12, 19, tzinfo=timezone.utc))
    log.record("you@example.com", 2)
    assert [w for _, w in log.sign_ins_for(" Me@Example.com")] == [5, 9]
    assert log.sign_ins_for("nobody@example.com") == []
    assert log.summary()["people"] == 2 and log.summary()["sign_ins"] == 3

    main(["--file", str(path), "--check", "me@example.com"])
    main(["--file", str(path), "--check", "nobody@example.com"])
    main(["--file", str(path)])
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("me@example.com signed in 2 times: first 2026-12-01") and out[0].endswith("9 workouts.")
    assert out[1] == "nobody@example.com has not signed in."
    assert out[2].startswith("2 people, 3 sign-ins")


def test_reading_a_missing_log_creates_nothing(tmp_path):
    log = UsageLog(tmp_path / "none.sqlite3")
    assert log.sign_ins_for("me@example.com") == [] and log.summary()["people"] == 0
    assert not (tmp_path / "none.sqlite3").exists()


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


def test_the_log_counts_people_and_finds_an_email(usage_database):
    log = UsageLog(usage_database)
    assert log.summary() == {"people": 0, "sign_ins": 0, "first": None, "last": None}
    log.record("me@example.com", 5, when=datetime(2026, 12, 1, tzinfo=timezone.utc))
    log.record("you@example.com", 2, when=datetime(2026, 12, 2, tzinfo=timezone.utc))
    UsageLog(usage_database).record(" ME@example.com", 9, when=datetime(2026, 12, 19, tzinfo=timezone.utc))
    assert log.sign_ins_for("me@example.com") == [("2026-12-01T00:00:00+00:00", 5), ("2026-12-19T00:00:00+00:00", 9)]
    assert log.sign_ins_for("nobody@example.com") == []
    assert log.summary() == {"people": 2, "sign_ins": 3, "first": "2026-12-01T00:00:00+00:00",
                             "last": "2026-12-19T00:00:00+00:00"}
