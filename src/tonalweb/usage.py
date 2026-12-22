"""A small sign-in log, so the owner can see how much Tonal Planner is used.

One row per sign-in: when (UTC), a scrambled form of the email used to sign in, and how many
workouts that account had. No email, password, name, token or IP address.

The scrambled form is an HMAC of the email (trimmed and lowercased) with a random salt made when the
log is created and kept inside it. The same email always gives the same hash, so distinct users can
be counted, and the owner can check whether a particular address has signed in
(`tonalweb-usage --check someone@example.com`), but the file doesn't list anyone. Anyone holding the
file can test an address they already suspect, so it's kept readable by the server's user only.

It's a plain SQLite file: open it with any SQLite tool, no database server needed.
"""

import argparse
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sign_ins (
    id INTEGER PRIMARY KEY,
    signed_in_at TEXT NOT NULL,   -- UTC, ISO 8601
    email_hash TEXT NOT NULL,     -- HMAC-SHA256 of the lowercased email, first 32 hex characters
    workouts INTEGER              -- the account's workout count at sign-in; NULL if Tonal didn't say
);
CREATE INDEX IF NOT EXISTS sign_ins_email_hash ON sign_ins (email_hash);
"""


def _normalize(email: str) -> str:
    return (email or "").strip().lower()


class UsageLog:
    def __init__(self, path: Union[str, Path]):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        with db:
            db.executescript(SCHEMA)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        return db

    @staticmethod
    def _salt(db: sqlite3.Connection) -> bytes:
        db.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('salt', ?)", (secrets.token_hex(32),))
        return bytes.fromhex(db.execute("SELECT value FROM meta WHERE key = 'salt'").fetchone()[0])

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
            with self._lock:
                db = self._connect()
                try:
                    with db:
                        db.execute("INSERT INTO sign_ins (signed_in_at, email_hash, workouts) VALUES (?, ?, ?)",
                                   (stamp, self._hash(self._salt(db), email), count))
                finally:
                    db.close()
        except (sqlite3.Error, OSError, ValueError) as error:
            logger.warning("The sign-in could not be logged to %s: %s", self.path, error)

    def sign_ins_for(self, email: str) -> list:
        """[(signed_in_at, workouts)] for this email, oldest first; [] if it never signed in."""
        if not self.path.exists() or not _normalize(email):
            return []
        db = self._connect()
        try:
            digest = self._hash(self._salt(db), _normalize(email))
            return db.execute("SELECT signed_in_at, workouts FROM sign_ins WHERE email_hash = ? ORDER BY id",
                              (digest,)).fetchall()
        finally:
            db.close()

    def summary(self) -> dict:
        if not self.path.exists():
            return {"people": 0, "sign_ins": 0, "first": None, "last": None}
        db = self._connect()
        try:
            people, count, first, last = db.execute(
                "SELECT COUNT(DISTINCT email_hash), COUNT(*), MIN(signed_in_at), MAX(signed_in_at) FROM sign_ins"
            ).fetchone()
        finally:
            db.close()
        return {"people": people, "sign_ins": count, "first": first, "last": last}


def default_usage_path() -> Optional[Path]:
    """$TONALWEB_DATA_DIR/usage.sqlite3, else ~/.local/share/tonalweb/usage.sqlite3. TONALWEB_DATA_DIR=off: no log."""
    folder = os.environ.get("TONALWEB_DATA_DIR")
    if folder and folder.strip().lower() in ("off", "none", "0", "false"):
        return None
    base = Path(folder) if folder else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "tonalweb"
    return base / "usage.sqlite3"


def main(argv=None) -> None:
    """`tonalweb-usage`: how many people have signed in, or whether one email has."""
    parser = argparse.ArgumentParser(description="Read Tonal Planner's sign-in log.")
    parser.add_argument("--check", metavar="EMAIL", help="show whether this email has signed in, and when")
    parser.add_argument("--file", help="the log to read (default: $TONALWEB_DATA_DIR/usage.sqlite3)")
    args = parser.parse_args(argv)
    path = Path(args.file) if args.file else default_usage_path()
    if path is None:
        parser.exit(1, "The sign-in log is turned off (TONALWEB_DATA_DIR=off).\n")
    log = UsageLog(path)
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
