import pytest

from tonalweb import cli, copydb, database
from tonalweb.database import DatabaseUnavailable, MySqlConnection, MySqlDatabase, SqliteDatabase
from tonalweb.librarydb import SCHEMA, LibraryStore, default_library_database
from tonalweb.usage import SCHEMA as USAGE_SCHEMA
from tonalweb.usage import UsageLog, default_usage_database
from tonalweb.users import Users

from test_librarydb import FakeClient

URL = "mysql://planner:p%40ss%2Fword@db.example:3307/planner"


@pytest.fixture(autouse=True)
def settings(monkeypatch, tmp_path):
    monkeypatch.delenv("TONALWEB_DATABASE", raising=False)
    monkeypatch.delenv("TONALWEB_MYSQL_URL", raising=False)
    monkeypatch.setenv("TONALWEB_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(database, "_mysql", {})


def test_sqlite_files_are_the_default_and_can_be_turned_off(monkeypatch, tmp_path):
    assert default_library_database().path == tmp_path / "library.sqlite3"
    assert default_usage_database().path == tmp_path / "usage.sqlite3" and default_usage_database().private
    monkeypatch.setenv("TONALWEB_DATA_DIR", "off")
    assert default_library_database() is None and default_usage_database() is None


def test_mysql_is_one_shared_database_even_with_no_data_folder(monkeypatch):
    monkeypatch.setenv("TONALWEB_DATABASE", " MySQL ")
    monkeypatch.setenv("TONALWEB_MYSQL_URL", URL)
    monkeypatch.setenv("TONALWEB_DATA_DIR", "off")
    chosen = default_library_database()
    assert isinstance(chosen, MySqlDatabase) and default_usage_database() is chosen
    assert chosen._options["password"] == "p@ss/word" and chosen._options["port"] == 3307
    assert str(chosen) == "db.example:3307/planner"   # what's logged: no user or password


def test_a_wrong_setting_says_what_to_fix_without_the_password(monkeypatch):
    monkeypatch.setenv("TONALWEB_DATABASE", "oracle")
    with pytest.raises(ValueError, match="sqlite or mysql"):
        default_library_database()
    monkeypatch.setenv("TONALWEB_DATABASE", "mysql")
    with pytest.raises(ValueError, match="TONALWEB_MYSQL_URL"):
        default_library_database()
    for url in ("postgres://u:hunter2@h/d", "mysql://u:hunter2@h", "mysql://h/d", "mysql://u:hunter2@/d"):
        with pytest.raises(ValueError, match="should look like") as raised:
            MySqlDatabase(url)
        assert "hunter2" not in str(raised.value)


@pytest.mark.parametrize("arguments, before, expected", [
    ([], None, None), (["--database", "mysql"], None, "mysql"), (["--database", "sqlite"], "mysql", "sqlite")])
def test_the_startup_switch_overrides_the_environment(monkeypatch, arguments, before, expected):
    import os
    monkeypatch.setenv("TONALWEB_DATABASE", before or "")
    if before is None:
        monkeypatch.delenv("TONALWEB_DATABASE")
    seen = {}
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **_: seen.update(kind=os.environ.get("TONALWEB_DATABASE")))
    monkeypatch.setattr("sys.argv", ["tonalweb", *arguments])
    cli.main()
    assert seen["kind"] == expected


def test_sql_is_translated_for_mysql():
    assert MySqlConnection.translate("INSERT INTO t (a) VALUES (?) ON CONFLICT(a) DO UPDATE SET a = excluded.a") == \
        "INSERT INTO t (a) VALUES (%s) AS excluded ON DUPLICATE KEY UPDATE a = excluded.a"
    assert MySqlConnection.translate("SELECT '%'") == "SELECT '%%'"


def test_an_unreachable_server_is_retried_later_not_fatal():
    down = MySqlDatabase("mysql://u:p@127.0.0.1:1/d")
    store = LibraryStore(down)   # starting up doesn't fail
    with pytest.raises(DatabaseUnavailable) as raised:
        store.browse()
    assert "127.0.0.1:1/d" in str(raised.value) and "u:p" not in str(raised.value)
    UsageLog(down).record("me@example.com", 1)   # never raises


def test_a_wrong_password_is_a_setup_mistake_that_stops_the_app(mysql):
    wrong = dict(mysql._options, password="nope")
    mysql._options = wrong
    with pytest.raises(mysql._pymysql.MySQLError) as raised:
        LibraryStore(mysql)
    assert raised.value.args[0] == 1045


def test_data_too_long_for_its_column_is_refused_not_cut_short(mysql):
    LibraryStore(mysql)
    with pytest.raises(mysql._pymysql.MySQLError):
        with mysql.connect(SCHEMA) as db:
            db.execute("INSERT INTO meta (`key`, value) VALUES (?, 'x')", ("k" * 65,))


@pytest.fixture
def sqlite_files(tmp_path):
    store = LibraryStore(tmp_path / "library.sqlite3", sleep=lambda s: None)
    store.claim_today()
    client = FakeClient()
    store.sync_map(client)
    store.sets_for(client, "w1")
    log = UsageLog(tmp_path / "usage.sqlite3")
    me = Users(log).signed_in("me@example.com", "Me")
    Users(log).save(me.email_hash, "Zoë", False)
    log.record("me@example.com", 5)
    log.record("you@example.com")
    return store, log


def test_copy_to_mysql_brings_everything_over(mysql, sqlite_files, monkeypatch, capsys):
    from conftest import MYSQL_URL
    store, log = sqlite_files
    monkeypatch.setenv("TONALWEB_MYSQL_URL", MYSQL_URL)
    copydb.main([])
    out = capsys.readouterr().out
    assert "workouts: 3" in out and "sign_ins: 2" in out

    copy, copied_log = LibraryStore(mysql, sleep=lambda s: None), UsageLog(mysql)
    assert copy.status() == store.status()
    by_id = lambda rows: sorted(rows, key=lambda w: w["id"])  # noqa: E731
    assert by_id(copy.browse()) == by_id(store.browse())
    assert copy.sets_for(None, "w1") == store.sets_for(None, "w1")   # no Tonal call needed
    assert not copy.has_unfinished_work() and not copy.claim_today()
    assert copied_log.summary() == log.summary()
    me = Users(copied_log).signed_in("me@example.com", "Me")
    assert (me.display_name, me.save_local_history) == ("Zoë", False)
    copied_log.record("me@example.com", 6)   # the salt came too, so it's still the same person
    assert copied_log.summary()["people"] == 2 and len(copied_log.sign_ins_for("me@example.com")) == 2

    with pytest.raises(SystemExit):
        copydb.main([])   # a second copy would mix with what's there
    assert "already has rows" in capsys.readouterr().err
    assert copied_log.summary()["sign_ins"] == 3


def test_copy_accepts_a_log_from_before_the_users_table(mysql, sqlite_files, tmp_path):
    with SqliteDatabase(tmp_path / "usage.sqlite3").connect(USAGE_SCHEMA) as db:
        db.execute("DROP TABLE users")
        db.execute("DROP TABLE config")   # newer still
        db.execute("DROP TABLE feedback")
    copied = copydb.copy_to_mysql(mysql, None, tmp_path / "usage.sqlite3")
    assert copied == {"sign_ins": 2}


def test_a_copy_that_does_not_match_saves_nothing(mysql, sqlite_files, monkeypatch, tmp_path):
    copy_table = copydb._copy_table

    def broken(source, db, table, key, replace=False):
        if table == "coaches":
            raise copydb.CopyError("doesn't match")
        return copy_table(source, db, table, key, replace)
    monkeypatch.setattr(copydb, "_copy_table", broken)
    with pytest.raises(copydb.CopyError):
        copydb.copy_to_mysql(mysql, tmp_path / "library.sqlite3", tmp_path / "usage.sqlite3")
    assert LibraryStore(mysql).status()["workouts"] == 0


def test_copy_needs_files_and_an_address(capsys, tmp_path):
    for arguments, message in ([], "no SQLite files"), (["--library", str(tmp_path / "x")], "no file at"):
        with pytest.raises(SystemExit):
            copydb.main(arguments)
        assert message in capsys.readouterr().err
    LibraryStore(SqliteDatabase(tmp_path / "library.sqlite3"))
    with pytest.raises(SystemExit):
        copydb.main([])
    assert "TONALWEB_MYSQL_URL" in capsys.readouterr().err
