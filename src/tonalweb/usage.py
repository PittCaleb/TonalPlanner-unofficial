"""A small sign-in log, so the owner can see how much TonalWeb is used.

One row per sign-in: when (UTC), a hashed form of the Tonal user ID, and how many workouts that
account had. No email, name, password, token or IP address. The hash is an HMAC of the Tonal user ID
with a random salt made when the log is first created and kept inside it, so the same person always
gets the same hash (distinct users can be counted) but the hash can't be matched to a Tonal account
without this file. It's a plain SQLite file: open it with any SQLite tool, no database server needed.
"""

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
    user_hash TEXT NOT NULL,      -- HMAC-SHA256 of the Tonal user ID, first 16 hex characters
    workouts INTEGER              -- the account's workout count at sign-in; NULL if Tonal didn't say
);
CREATE INDEX IF NOT EXISTS sign_ins_user ON sign_ins (user_hash);
"""


class UsageLog:
    def __init__(self, path: Union[str, Path]):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._salt: Optional[bytes] = None

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        db.executescript(SCHEMA)
        return db

    def _salt_for(self, db: sqlite3.Connection) -> bytes:
        if self._salt is None:
            row = db.execute("SELECT value FROM meta WHERE key = 'salt'").fetchone()
            if row is None:
                value = secrets.token_hex(32)
                db.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('salt', ?)", (value,))
                row = db.execute("SELECT value FROM meta WHERE key = 'salt'").fetchone()
            self._salt = bytes.fromhex(row[0])
        return self._salt

    def record(self, user_id: str, workouts: Optional[int] = None, when: Optional[datetime] = None) -> None:
        """Adds one sign-in. Never raises: a broken log must not stop anyone signing in."""
        if not user_id:
            return
        stamp = (when or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
        count = int(workouts) if isinstance(workouts, (int, float)) and not isinstance(workouts, bool) else None
        try:
            with self._lock:
                db = self._connect()
                try:
                    with db:
                        digest = hmac.new(self._salt_for(db), str(user_id).encode(), hashlib.sha256).hexdigest()[:16]
                        db.execute("INSERT INTO sign_ins (signed_in_at, user_hash, workouts) VALUES (?, ?, ?)",
                                   (stamp, digest, count))
                finally:
                    db.close()
        except (sqlite3.Error, OSError, ValueError) as error:
            logger.warning("The sign-in could not be logged to %s: %s", self.path, error)


def default_usage_path() -> Optional[Path]:
    """$TONALWEB_DATA_DIR/usage.sqlite3, else ~/.local/share/tonalweb/usage.sqlite3. TONALWEB_DATA_DIR=off: no log."""
    folder = os.environ.get("TONALWEB_DATA_DIR")
    if folder and folder.strip().lower() in ("off", "none", "0", "false"):
        return None
    base = Path(folder) if folder else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "tonalweb"
    return base / "usage.sqlite3"
