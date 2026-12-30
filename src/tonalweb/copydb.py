"""`tonalweb-copy-to-mysql`: copies the SQLite library and sign-in log into the MySQL database at $TONALWEB_MYSQL_URL.

Stop Tonal Planner first, so nothing is written to the files during the copy. The SQLite files are only read, and
stay as they are. The copy goes in all at once or not at all: every row is read back from MySQL and compared before
it's saved. It won't copy into a database that already holds a library or sign-ins.
"""

import argparse
import sqlite3
from pathlib import Path
from typing import Dict, Optional

from . import librarydb, usage
from .database import MySqlDatabase, mysql_from_settings, table_columns

# The tables in each file, with the columns that identify a row.
LIBRARY_TABLES = {"workouts": "id", "workout_movements": "workout_id, movement_id", "programs": "id",
                  "program_workouts": "program_id, workout_id", "coaches": "id", "movements": "id"}
USAGE_TABLES = {"sign_ins": "id", "users": "email_hash", "config": "name", "feedback": "id"}


class CopyError(Exception):
    pass


def copy_to_mysql(target: MySqlDatabase, library: Optional[Path], log: Optional[Path]) -> Dict[str, int]:
    """Copies the files that are given. Returns the rows copied, by table."""
    copied: Dict[str, int] = {}
    with target.connect(usage.SCHEMA):
        pass   # creates the log's tables; the connection below creates the library's
    with target.connect(librarydb.SCHEMA) as db:
        for path, tables in ((library, LIBRARY_TABLES), (log, USAGE_TABLES)):
            if not path:
                continue
            source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
            source.row_factory = sqlite3.Row
            try:
                source.execute("BEGIN")   # one view of the file throughout
                # A file from an older version may not have the newer tables yet.
                tables = {table: key for table, key in tables.items() if table_columns(source, table)}
                for table in tables:
                    if db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]:
                        raise CopyError(f"The MySQL table {table} already has rows in it, so nothing was copied.")
                for table, key in tables.items():
                    copied[table] = _copy_table(source, db, table, key)
                if tables.get("sign_ins") and "session_count" not in table_columns(source, "users"):
                    for sql in usage.FILL_USERS:   # an older file: what opening it with this version would have added
                        db.execute(sql)
                _copy_table(source, db, "meta", "`key`", replace=True)
            finally:
                source.close()
    return copied


def _copy_table(source: sqlite3.Connection, db, table: str, key: str, replace: bool = False) -> int:
    columns = ", ".join(f"`{name}`" for name in table_columns(source, table))
    read = f"SELECT {columns} FROM {table} ORDER BY {key}"
    rows = [tuple(row) for row in source.execute(read)]
    marks = ", ".join("?" * (columns.count(",") + 1))
    update = f" ON CONFLICT({key}) DO UPDATE SET value = excluded.value" if replace else ""
    db.executemany(f"INSERT INTO {table} ({columns}) VALUES ({marks}){update}", rows)
    saved = [tuple(row.values()) for row in db.execute(read).fetchall()]
    # `meta` is shared by the library and the log, so it can hold the other's rows as well.
    if (set(rows) - set(saved)) if replace else (saved != rows):
        raise CopyError(f"The copy of {table} doesn't match the original, so nothing was saved.")
    return len(rows)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        description="Copy Tonal Planner's SQLite library and sign-in log into the MySQL database at TONALWEB_MYSQL_URL. "
                    "Stop Tonal Planner first.")
    parser.add_argument("--library", type=Path, help="default: library.sqlite3 in TONALWEB_DATA_DIR")
    parser.add_argument("--usage", type=Path, help="default: usage.sqlite3 in TONALWEB_DATA_DIR")
    args = parser.parse_args(argv)
    for path in (args.library, args.usage):
        if path and not path.exists():
            parser.exit(1, f"There's no file at {path}.\n")
    library, log = (given or (default if default and default.exists() else None) for given, default in
                    ((args.library, librarydb.default_library_db_path()), (args.usage, usage.default_usage_path())))
    if not library and not log:
        parser.exit(1, "There are no SQLite files to copy.\n")
    try:
        target = mysql_from_settings()
    except (ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    try:
        copied = copy_to_mysql(target, library, log)
    except (CopyError, *target.errors) as error:
        parser.exit(1, f"{error}\n")
    print(f"Copied to {target} and checked:")
    for table, count in copied.items():
        print(f"{table:>18}: {count}")


if __name__ == "__main__":
    main()
