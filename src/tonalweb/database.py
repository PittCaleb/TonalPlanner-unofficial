"""Where Tonal Planner keeps its data: SQLite files (the default, nothing to set up) or a MySQL database.

Chosen when the server starts, by `tonalweb --database sqlite|mysql` or $TONALWEB_DATABASE:

* sqlite: library.sqlite3 and usage.sqlite3 in $TONALWEB_DATA_DIR (default ~/.local/share/tonalweb; "off" for none).
* mysql: one database for both, at $TONALWEB_MYSQL_URL (mysql://user:password@host:3306/name). Needs MySQL 8.0.19 or
  newer and the driver: pip install "tonalweb-unofficial[mysql]".

The rest of the app writes one set of SQL, in SQLite's form, and MySqlDatabase translates the few parts MySQL spells
differently: `?` placeholders, ON CONFLICT ... DO UPDATE, and an automatic id. Column types are ones both accept
(SQLite reads VARCHAR and MEDIUMTEXT as TEXT). `key` is a reserved word in MySQL, so it's always in backticks.
"""

import logging
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Sequence, Union
from urllib.parse import unquote, urlsplit

logger = logging.getLogger(__name__)

KINDS = ("sqlite", "mysql")


class DatabaseUnavailable(Exception):
    """The database server can't be reached right now. What's saved is unaffected."""


class Index(NamedTuple):
    name: str
    table: str
    column: str


class Column(NamedTuple):
    """A column added to a table after its first release. It's in the CREATE TABLE too, for new databases."""
    table: str
    name: str
    definition: str
    fill: Sequence[str] = ()   # statements to run once, right after it's added to an existing table


class Schema(NamedTuple):
    tables: Sequence[str]      # CREATE TABLE IF NOT EXISTS statements
    indexes: Sequence[Index]
    columns: Sequence[Column] = ()


class SqliteDatabase:
    """One SQLite file, created when first used."""

    kind = "sqlite"
    errors = (sqlite3.Error, OSError)

    def __init__(self, path: Union[str, Path], private: bool = False):
        self.path = Path(path)
        self.private = private   # readable by this user only

    def __str__(self) -> str:
        return str(self.path)

    def exists(self) -> bool:
        return self.path.exists()

    @contextmanager
    def connect(self, schema: Schema) -> Iterator[sqlite3.Connection]:
        """A connection with the tables in place. Saves the changes at the end, or none of them on an error."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        try:
            if self.private:
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA journal_mode=WAL")
            for table in schema.tables:
                db.execute(table)
            for column in schema.columns:
                if column.name not in table_columns(db, column.table):
                    self._add(db, column)
            for index in schema.indexes:
                db.execute(f"CREATE INDEX IF NOT EXISTS {index.name} ON {index.table} ({index.column})")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _add(db: sqlite3.Connection, column: Column) -> None:
        """Adds and fills the column, or neither. Another connection may get there first, so it looks again."""
        db.execute("BEGIN IMMEDIATE")
        with db:
            if column.name not in table_columns(db, column.table):
                db.execute(f"ALTER TABLE {column.table} ADD COLUMN {column.name} {column.definition}")
                for sql in column.fill:
                    db.execute(sql)


class MySqlDatabase:
    """One MySQL database, shared by the library and the sign-in log. The database itself must already exist."""

    kind = "mysql"
    MAX_CONNECTIONS = 8     # at once; more wait their turn, so a busy moment can't use up a shared server's connections
    ROWS_AT_ONCE = 200      # rows per statement in executemany

    # MySQL's codes for "can't connect", "went away", "too many connections" and "shutting down". Others, like a wrong
    # password or an unknown database, are setup mistakes and are raised as they are.
    UNAVAILABLE = {1040, 1053, 2002, 2003, 2006, 2013, 2055}

    def __init__(self, url: str):
        try:
            import pymysql
        except ImportError:
            raise RuntimeError('MySQL needs its driver: pip install "tonalweb-unofficial[mysql]"') from None
        self._pymysql = pymysql
        self.errors = (pymysql.MySQLError, OSError, DatabaseUnavailable)
        parts = urlsplit(url)
        name = unquote(parts.path.lstrip("/"))
        # The message leaves the URL out: it holds the password.
        if parts.scheme != "mysql" or not parts.hostname or not parts.username or not name or "/" in name:
            raise ValueError("The MySQL address should look like mysql://user:password@host:3306/database "
                             "(write special characters in the password as %XX)")
        self.name = name
        self._where = f"{parts.hostname}:{parts.port or 3306}/{name}"
        self._options = dict(
            host=parts.hostname, port=parts.port or 3306, user=unquote(parts.username),
            password=unquote(parts.password or ""), database=name, charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor, connect_timeout=5, read_timeout=60, write_timeout=60,
            # Whatever the server's own settings: refuse data that doesn't fit rather than cut it short, and don't
            # cut long GROUP_CONCAT lists (a workout's movements) at MySQL's usual 1,024 characters.
            init_command="SET SESSION sql_mode = 'STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION', "
                         "SESSION group_concat_max_len = 1000000",
        )
        self._slots = threading.BoundedSemaphore(self.MAX_CONNECTIONS)
        self._ready: set = set()   # schemas already created by this process
        self._ready_lock = threading.Lock()

    def __str__(self) -> str:
        return self._where   # no user or password

    def exists(self) -> bool:
        return True

    @contextmanager
    def connect(self, schema: Schema) -> Iterator["MySqlConnection"]:
        """A connection with the tables in place. Saves the changes at the end, or none of them on an error."""
        with self._slots:
            try:
                raw = self._pymysql.connect(**self._options)
                try:
                    db = MySqlConnection(raw)
                    self._create(db, schema)
                    yield db
                    raw.commit()
                finally:
                    raw.close()   # drops anything not committed
            except self._pymysql.MySQLError as error:
                if error.args and error.args[0] in self.UNAVAILABLE:
                    raise DatabaseUnavailable(f"MySQL at {self} can't be reached (error {error.args[0]})") from error
                raise

    def _create(self, db: "MySqlConnection", schema: Schema) -> None:
        key = id(schema)
        with self._ready_lock:
            if key in self._ready:
                return
            have = {row["name"] for row in db.execute(
                "SELECT table_name AS name FROM information_schema.tables WHERE table_schema = DATABASE()")}
            for table in schema.tables:
                if re.search(r"EXISTS (\w+)", table)[1] not in have:
                    table = table.replace("INTEGER PRIMARY KEY", "BIGINT AUTO_INCREMENT PRIMARY KEY")
                    # A binary collation compares and sorts text exactly, as SQLite does.
                    db.execute(table.rstrip().rstrip(";")
                               + " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin")
            columns = {(row["t"], row["c"]) for row in db.execute(
                "SELECT table_name AS t, column_name AS c FROM information_schema.columns"
                " WHERE table_schema = DATABASE()")}
            for column in schema.columns:
                if (column.table, column.name) not in columns:
                    db.execute(f"ALTER TABLE {column.table} ADD COLUMN {column.name} {column.definition}")
                    for sql in column.fill:
                        db.execute(sql)
                    db.commit()   # MySQL keeps the new column whatever happens next, so keep what fills it as well
            indexes = {(row["t"], row["i"]) for row in db.execute(
                "SELECT DISTINCT table_name AS t, index_name AS i FROM information_schema.statistics"
                " WHERE table_schema = DATABASE()")}
            for index in schema.indexes:
                if (index.table, index.name) not in indexes:
                    db.execute(f"CREATE INDEX {index.name} ON {index.table} ({index.column})")
            self._ready.add(key)


class MySqlConnection:
    """The parts of sqlite3's connection the app uses, on MySQL."""

    VALUES = re.compile(r"\bVALUES\s*(\([^()]*\))")

    def __init__(self, raw: Any):
        self._raw = raw

    @staticmethod
    def translate(sql: str) -> str:
        sql = re.sub(r"\bON CONFLICT\s*\([^)]*\)\s*DO UPDATE SET\b", "AS excluded ON DUPLICATE KEY UPDATE", sql)
        return sql.replace("%", "%%").replace("?", "%s")

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> Any:
        cursor = self._raw.cursor()
        cursor.execute(self.translate(sql), tuple(parameters))
        return cursor

    def commit(self) -> None:
        self._raw.commit()

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        """An INSERT for many rows, in batches, since each statement is a trip to the server."""
        rows = list(rows)
        sql = self.translate(sql)
        match = self.VALUES.search(sql)
        for start in range(0, len(rows), MySqlDatabase.ROWS_AT_ONCE):
            batch = rows[start:start + MySqlDatabase.ROWS_AT_ONCE]
            many = sql[:match.start(1)] + ", ".join([match[1]] * len(batch)) + sql[match.end(1):]
            self._raw.cursor().execute(many, [value for row in batch for value in row])


Database = Union[SqliteDatabase, MySqlDatabase]


def as_database(where: Union[str, Path, Database], private: bool = False) -> Database:
    """A path is a SQLite file; a database is itself."""
    return where if isinstance(where, (SqliteDatabase, MySqlDatabase)) else SqliteDatabase(where, private=private)


def database_kind() -> str:
    kind = (os.environ.get("TONALWEB_DATABASE") or "sqlite").strip().lower()
    if kind not in KINDS:
        raise ValueError(f"TONALWEB_DATABASE should be sqlite or mysql, not {kind!r}")
    return kind


def data_file(name: str) -> Optional[Path]:
    """$TONALWEB_DATA_DIR/<name>, else ~/.local/share/tonalweb/<name>. TONALWEB_DATA_DIR=off: none."""
    folder = os.environ.get("TONALWEB_DATA_DIR")
    if folder and folder.strip().lower() in ("off", "none", "0", "false"):
        return None
    base = Path(folder) if folder else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "tonalweb"
    return base / name


_mysql: Dict[str, MySqlDatabase] = {}


def mysql_from_settings() -> MySqlDatabase:
    url = os.environ.get("TONALWEB_MYSQL_URL")
    if not url:
        raise ValueError("To use MySQL, set TONALWEB_MYSQL_URL to mysql://user:password@host:3306/database")
    if url not in _mysql:
        _mysql[url] = MySqlDatabase(url)   # one for the library and the log, so they share its connection limit
    return _mysql[url]


def configured_database(file_name: str, private: bool = False) -> Optional[Database]:
    """The database chosen in the settings; `file_name` is the file to use if that's SQLite. None if turned off."""
    if database_kind() == "mysql":
        return mysql_from_settings()
    path = data_file(file_name)
    return SqliteDatabase(path, private=private) if path else None


def table_columns(db: sqlite3.Connection, table: str) -> List[str]:
    return [row["name"] for row in db.execute(f"PRAGMA table_info({table})")]
