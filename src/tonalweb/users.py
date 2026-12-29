"""One row per person who has signed in: when they first and last did, and their settings.

It sits beside the sign-in log (usage.py), in the same database, and a person is known by the same salted hash of
their email. A new setting gets a column of its own, with a default: in the CREATE TABLE and the `columns` list in
usage.py (which adds it to databases that already exist), and a field in User.

The settings travel in the encrypted session cookie, so pages don't read the database: a change made on one device
reaches the others when they next sign in.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional, Tuple

from .usage import SCHEMA, UsageLog, _normalize

logger = logging.getLogger(__name__)

# Raise this when the privacy page changes in a way people should be told about: everyone is shown one notice, at
# their next sign-in. People new to Tonal Planner aren't, since nothing changed for them.
PRIVACY_VERSION = 1

MAX_NAME = 40


@dataclass
class User:
    email_hash: str
    display_name: str
    save_local_history: bool
    privacy_seen: int


def clean_name(value: Any) -> str:
    """A display name on one line, without control characters. Raises ValueError if it's too long or not text."""
    if not isinstance(value, str):
        raise ValueError("That name couldn't be read.")
    name = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    if len(name) > MAX_NAME:
        raise ValueError(f"Please keep the name to {MAX_NAME} characters.")
    return name


class Users:
    def __init__(self, log: UsageLog):
        self._log = log
        self.database = log.database

    def find(self, email: str) -> Tuple[Optional[str], bool]:
        """(their id, whether they've signed in before). The id is None if the database isn't working."""
        try:
            with self.database.connect(SCHEMA) as db:
                key = self._log._hash(self._log._salt(db), _normalize(email))
                known = any(db.execute(f"SELECT 1 AS found FROM {table} WHERE email_hash = ? LIMIT 1", (key,)).fetchone()
                            for table in ("users", "sign_ins"))
            return key, known
        except (*self.database.errors, ValueError) as error:
            logger.warning("Couldn't check for an earlier sign-in in %s: %s", self.database, error)
            return None, False

    def signed_in(self, email: str, tonal_name: str, when: Optional[datetime] = None) -> Optional[User]:
        """Notes a sign-in and returns the person's row, made if this is their first. Call it before the log records
        the sign-in. None if the database isn't working: that must not stop anyone signing in."""
        email = _normalize(email)
        if not email:
            return None
        now = (when or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
        try:
            with self.database.connect(SCHEMA) as db:
                key = self._log._hash(self._log._salt(db), email)
                # People who signed in before this table existed are in the log, and get their real first sign-in.
                log = db.execute("SELECT MIN(signed_in_at) AS first_at, COUNT(*) AS n FROM sign_ins"
                                 " WHERE email_hash = ?", (key,)).fetchone()
                before = log["first_at"]
                db.execute("INSERT INTO users (email_hash, first_login_at, last_login_at, display_name, privacy_seen,"
                           " session_count) VALUES (?, ?, ?, ?, ?, ?)"
                           " ON CONFLICT(email_hash) DO UPDATE SET last_login_at = excluded.last_login_at,"
                           " session_count = users.session_count + 1,"
                           " display_name = CASE WHEN users.display_name = '' THEN excluded.display_name"
                           " ELSE users.display_name END",
                           (key, before or now, now, clean_name(tonal_name[:MAX_NAME]),
                            0 if before else PRIVACY_VERSION, log["n"] + 1))
                row = db.execute("SELECT * FROM users WHERE email_hash = ?", (key,)).fetchone()
            return User(key, row["display_name"], bool(row["save_local_history"]), row["privacy_seen"])
        except (*self.database.errors, ValueError) as error:
            logger.warning("Signed in without settings from %s: %s", self.database, error)
            return None

    def save(self, email_hash: str, display_name: str, save_local_history: bool) -> None:
        with self.database.connect(SCHEMA) as db:
            db.execute("UPDATE users SET display_name = ?, save_local_history = ? WHERE email_hash = ?",
                       (display_name, int(save_local_history), email_hash))

    def privacy_notice_seen(self, email_hash: str) -> None:
        with self.database.connect(SCHEMA) as db:
            db.execute("UPDATE users SET privacy_seen = ? WHERE email_hash = ?", (PRIVACY_VERSION, email_hash))
