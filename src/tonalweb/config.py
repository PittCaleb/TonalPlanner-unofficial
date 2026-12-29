"""Settings for the whole site that can be changed while it runs, in the `config` table beside the sign-in log.

One row per setting. A change is picked up within CHECK_SECONDS, with no restart. To add one, add it to SETTINGS and
read it with Config.number(). A row is made for each the first time it's read, so the table shows what there is.

`tonalweb-config` lists them; `tonalweb-config NAME VALUE` changes one.
"""

import argparse
import logging
import threading
import time
from typing import Callable, Dict, NamedTuple, Optional

from .database import Database, as_database
from .usage import SCHEMA, default_usage_database

logger = logging.getLogger(__name__)

CHECK_SECONDS = 10


class Setting(NamedTuple):
    default: int
    about: str


SETTINGS: Dict[str, Setting] = {
    "new_user_line_at": Setting(20, "New people wait in line once this many histories are loading or about to. 0: no line"),
}


def read_all(database: Database) -> Dict[str, str]:
    with database.connect(SCHEMA) as db:
        saved = {row["name"]: row["value"] for row in db.execute("SELECT name, value FROM config").fetchall()}
        for name in SETTINGS.keys() - saved.keys():
            db.execute("INSERT INTO config (name, value) VALUES (?, ?)"
                       " ON CONFLICT(name) DO UPDATE SET value = config.value", (name, str(SETTINGS[name].default)))
            saved[name] = str(SETTINGS[name].default)
    return saved


def save(database: Database, name: str, value: int) -> None:
    if name not in SETTINGS:
        raise ValueError(f"There's no setting called {name}.")
    if value < 0:
        raise ValueError("The value can't be below 0.")
    with database.connect(SCHEMA) as db:
        db.execute("INSERT INTO config (name, value) VALUES (?, ?)"
                   " ON CONFLICT(name) DO UPDATE SET value = excluded.value", (name, str(value)))


class Config:
    def __init__(self, database: Optional[Database], clock: Callable[[], float] = time.monotonic):
        self.database = database
        self._clock = clock
        self._lock = threading.Lock()
        self._values: Dict[str, str] = {}
        self._next_check = float("-inf")

    def due(self) -> bool:
        """Whether it's time to read the table again. True for one caller only, who should then call refresh()."""
        with self._lock:
            if self.database is None or self._clock() < self._next_check:
                return False
            self._next_check = self._clock() + CHECK_SECONDS
            return True

    def refresh(self) -> None:
        """Reads the table. If it can't be read, the values from last time stay."""
        try:
            self._values = read_all(self.database)
        except self.database.errors as error:
            logger.warning("The site's settings could not be read from %s: %s", self.database, error)

    def number(self, name: str) -> int:
        """The value as last read, or its default if it's missing or isn't a whole number from 0 up."""
        try:
            value = int(self._values[name])
            if value >= 0:
                return value
        except (KeyError, ValueError):
            pass
        return SETTINGS[name].default


def main(argv=None) -> None:
    """`tonalweb-config`: lists the site's settings, or changes one."""
    parser = argparse.ArgumentParser(description="Show or change Tonal Planner's settings. Changes reach the running "
                                                 f"site within {CHECK_SECONDS} seconds.")
    parser.add_argument("name", nargs="?", choices=sorted(SETTINGS))
    parser.add_argument("value", nargs="?", type=int)
    parser.add_argument("--file", help="a SQLite sign-in log to use (default: the database chosen in the settings)")
    args = parser.parse_args(argv)
    database = as_database(args.file, private=True) if args.file else default_usage_database()
    if database is None:
        parser.exit(1, "There's no database to keep settings in (TONALWEB_DATA_DIR=off).\n")
    if args.value is not None:
        try:
            save(database, args.name, args.value)
        except ValueError as error:
            parser.exit(1, f"{error}\n")
    values = read_all(database)
    for name in [args.name] if args.name else sorted(SETTINGS):
        print(f"{name} = {values[name]}   ({SETTINGS[name].about})")


if __name__ == "__main__":
    main()
