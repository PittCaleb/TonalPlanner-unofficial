"""A small sign-in log, so the owner can see how much Tonal Planner is used.

One row per sign-in: when (UTC), a hash of the email used to sign in, and how many workouts that
account had. The `users` table beside it (users.py) has one row per person, under the same hash,
with their settings and display name. Neither has an email, password, token or IP address. The `feedback` table
(feedback.py) holds messages people send, with an email address only if they give one.

The hash is an HMAC of the email (trimmed and lowercased) with a random salt made when the
log is created and kept inside it. The same email always gives the same hash, so distinct users can
be counted, and the owner can check whether a particular address has signed in
(`tonalweb-usage --check someone@example.com`), but the file doesn't list anyone. Anyone holding the
file can test an address they already suspect, so it's kept readable by the server's user only.

It's kept in SQLite (usage.sqlite3, a plain file any SQLite tool can open) or MySQL: see database.py.
"""

import argparse
import hashlib
import hmac
import logging
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Union

from .database import Column, Database, Index, Schema, SqliteDatabase, as_database, configured_database, data_file

logger = logging.getLogger(__name__)

USAGE_FILE = "usage.sqlite3"

# Makes `users` agree with the log: how often each person has signed in, and a row for anyone who doesn't have one yet.
# Their name is left blank, since the log has none; it's filled in at their next sign-in.
FILL_USERS = (
    "UPDATE users SET session_count ="
    " (SELECT COUNT(*) FROM sign_ins WHERE sign_ins.email_hash = users.email_hash)",
    "INSERT INTO users (email_hash, first_login_at, last_login_at, display_name, session_count)"
    " SELECT email_hash, MIN(signed_in_at), MAX(signed_in_at), '', COUNT(*) FROM sign_ins"
    " WHERE email_hash NOT IN (SELECT email_hash FROM users) GROUP BY email_hash",
)

# In MySQL, `meta` is the library's table too; the log keeps only its salt there.
SCHEMA = Schema(tables=(
    "CREATE TABLE IF NOT EXISTS meta (`key` VARCHAR(64) PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS sign_ins (
        id INTEGER PRIMARY KEY,
        signed_in_at VARCHAR(64) NOT NULL,   -- UTC, ISO 8601
        email_hash VARCHAR(64) NOT NULL,     -- HMAC-SHA256 of the lowercased email, first 32 hex characters
        workouts INTEGER                     -- the account's workout count at sign-in; NULL if Tonal didn't say
    )""",
    """CREATE TABLE IF NOT EXISTS users (
        email_hash VARCHAR(64) PRIMARY KEY,      -- the same hash as in sign_ins
        first_login_at VARCHAR(64) NOT NULL,     -- UTC, ISO 8601
        last_login_at VARCHAR(64) NOT NULL,
        display_name VARCHAR(80) NOT NULL,       -- starts as the first name Tonal has; blank until they sign in
        save_local_history INTEGER NOT NULL DEFAULT 1,   -- keep their history in their own browser between visits
        privacy_seen INTEGER NOT NULL DEFAULT 0, -- the last privacy notice they closed: see PRIVACY_VERSION
        session_count INTEGER NOT NULL DEFAULT 0 -- how many times they've signed in
    )""",
    """CREATE TABLE IF NOT EXISTS config (
        name VARCHAR(64) PRIMARY KEY,        -- a setting for the whole site: see config.py
        value TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY,              -- messages from the Feedback page: see feedback.py
        sent_at VARCHAR(64) NOT NULL,        -- UTC, ISO 8601
        kind VARCHAR(16) NOT NULL,           -- feature, bug or contact
        headline TEXT NOT NULL,
        details TEXT NOT NULL,
        page TEXT NOT NULL,                  -- the page it's about; blank if not given
        email TEXT NOT NULL,                 -- for a reply; blank if not given
        version VARCHAR(32) NOT NULL         -- the site's version when it was sent
    )""",
), indexes=(
    Index("sign_ins_email_hash", "sign_ins", "email_hash"),
), columns=(
    Column("users", "session_count", "INTEGER NOT NULL DEFAULT 0", fill=FILL_USERS),
))


def _normalize(email: str) -> str:
    return (email or "").strip().lower()


class UsageLog:
    def __init__(self, database: Union[str, Path, Database]):
        self.database = as_database(database, private=True)
        self._lock = threading.Lock()

    @staticmethod
    def _salt(db: Any) -> bytes:
        db.execute("INSERT INTO meta (`key`, value) VALUES ('salt', ?) ON CONFLICT(`key`) DO UPDATE SET value = meta.value",
                   (secrets.token_hex(32),))
        return bytes.fromhex(db.execute("SELECT value FROM meta WHERE `key` = 'salt'").fetchone()["value"])

    @staticmethod
    def _hash(salt: bytes, email: str) -> str:
        return hmac.new(salt, email.encode(), hashlib.sha256).hexdigest()[:32]

    def record(self, email: str, workouts: Optional[int] = None, when: Optional[datetime] = None) -> None:
        """Adds one sign-in. Never raises: a broken log must not stop anyone signing in."""
        email = _normalize(email)
        if not email:
            return
        stamp = (when or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
        count = int(workouts) if isinstance(workouts, (int, float)) and not isinstance(workouts, bool) else None
        try:
            with self._lock, self.database.connect(SCHEMA) as db:
                db.execute("INSERT INTO sign_ins (signed_in_at, email_hash, workouts) VALUES (?, ?, ?)",
                           (stamp, self._hash(self._salt(db), email), count))
        except (*self.database.errors, ValueError) as error:
            logger.warning("The sign-in could not be logged to %s: %s", self.database, error)

    def sign_ins_for(self, email: str) -> list:
        """[(signed_in_at, workouts)] for this email, oldest first; [] if it never signed in."""
        if not self.database.exists() or not _normalize(email):
            return []
        with self.database.connect(SCHEMA) as db:
            digest = self._hash(self._salt(db), _normalize(email))
            rows = db.execute("SELECT signed_in_at, workouts FROM sign_ins WHERE email_hash = ? ORDER BY id",
                              (digest,)).fetchall()
        return [(row["signed_in_at"], row["workouts"]) for row in rows]

    def summary(self) -> dict:
        if not self.database.exists():
            return {"people": 0, "sign_ins": 0, "first": None, "last": None}
        with self.database.connect(SCHEMA) as db:
            row = db.execute("SELECT COUNT(DISTINCT email_hash) AS people, COUNT(*) AS sign_ins,"
                             " MIN(signed_in_at) AS first_at, MAX(signed_in_at) AS last_at FROM sign_ins").fetchone()
        return {"people": row["people"], "sign_ins": row["sign_ins"], "first": row["first_at"], "last": row["last_at"]}


def default_usage_path() -> Optional[Path]:
    """The log's SQLite file: usage.sqlite3 in the data folder. None if TONALWEB_DATA_DIR is off."""
    return data_file(USAGE_FILE)


def default_usage_database() -> Optional[Database]:
    """Where the settings say to keep the log, or None if it's turned off."""
    return configured_database(USAGE_FILE, private=True)


def main(argv=None) -> None:
    """`tonalweb-usage`: how many people have signed in, or whether one email has."""
    parser = argparse.ArgumentParser(description="Read Tonal Planner's sign-in log.")
    parser.add_argument("--check", metavar="EMAIL", help="show whether this email has signed in, and when")
    parser.add_argument("--file", help="a SQLite log to read (default: the database chosen in the settings)")
    args = parser.parse_args(argv)
    database = SqliteDatabase(args.file, private=True) if args.file else default_usage_database()
    if database is None:
        parser.exit(1, "The sign-in log is turned off (TONALWEB_DATA_DIR=off).\n")
    log = UsageLog(database)
    if args.check:
        rows = log.sign_ins_for(args.check)
        if not rows:
            print(f"{args.check.strip()} has not signed in.")
            return
        print(f"{args.check.strip()} signed in {len(rows)} time{'s' if len(rows) != 1 else ''}: "
              f"first {rows[0][0]}, last {rows[-1][0]}, {rows[-1][1] if rows[-1][1] is not None else '?'} workouts.")
        return
    s = log.summary()
    print(f"{s['people']} people, {s['sign_ins']} sign-ins" + (f", {s['first']} to {s['last']}." if s["first"] else "."))


if __name__ == "__main__":
    main()
