"""A small sign-in log, so the owner can see how much TonalWeb is used.

One row per sign-in: when (UTC), the email used to sign in (trimmed and lowercased, so one person
counts once), and how many workouts that account had. No password, name, token or IP address.
It's a plain SQLite file: open it with any SQLite tool, no database server needed.
"""

import logging
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS sign_ins (
    id INTEGER PRIMARY KEY,
    signed_in_at TEXT NOT NULL,   -- UTC, ISO 8601
    email TEXT NOT NULL,          -- trimmed and lowercased
    workouts INTEGER              -- the account's workout count at sign-in; NULL if Tonal didn't say
);
CREATE INDEX IF NOT EXISTS sign_ins_email ON sign_ins (email);
"""


class UsageLog:
    def __init__(self, path: Union[str, Path]):
        self.path = Path(path)
        self._lock = threading.Lock()

    def record(self, email: str, workouts: Optional[int] = None, when: Optional[datetime] = None) -> None:
        """Adds one sign-in. Never raises: a broken log must not stop anyone signing in."""
        email = (email or "").strip().lower()
        if not email:
            return
        stamp = (when or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
        count = int(workouts) if isinstance(workouts, (int, float)) and not isinstance(workouts, bool) else None
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                db = sqlite3.connect(self.path, timeout=5)
                try:
                    with db:
                        db.executescript(SCHEMA)
                        db.execute("INSERT INTO sign_ins (signed_in_at, email, workouts) VALUES (?, ?, ?)",
                                   (stamp, email, count))
                finally:
                    db.close()
                try:
                    os.chmod(self.path, 0o600)   # emails: readable by the server's own user only
                except OSError:
                    pass
        except (sqlite3.Error, OSError, ValueError) as error:
            logger.warning("The sign-in could not be logged to %s: %s", self.path, error)


def default_usage_path() -> Optional[Path]:
    """$TONALWEB_DATA_DIR/usage.sqlite3, else ~/.local/share/tonalweb/usage.sqlite3. TONALWEB_DATA_DIR=off: no log."""
    folder = os.environ.get("TONALWEB_DATA_DIR")
    if folder and folder.strip().lower() in ("off", "none", "0", "false"):
        return None
    base = Path(folder) if folder else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "tonalweb"
    return base / "usage.sqlite3"
