"""Messages sent from the Feedback page: feature requests, bug reports and anything else.

They're kept in the `feedback` table beside the sign-in log (usage.py), with only what the person typed, the time and
the site's version. A message isn't tied to an account: the only way to know who sent one is the email address they
chose to give.

`tonalweb-feedback` lists them, newest first; `tonalweb-feedback --delete ID` removes one.
"""

import argparse
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, NamedTuple, Optional

from . import __version__
from .database import Database, as_database
from .usage import SCHEMA, default_usage_database

KINDS = {"feature": "Feature request", "bug": "Bug report", "contact": "Contact"}
MAX_HEADLINE = 120
MAX_DETAILS = 5000
MAX_PAGE = 500
MAX_EMAIL = 254


class Message(NamedTuple):
    kind: str
    headline: str
    details: str
    page: str
    email: str


def _text(value: Any, what: str, limit: int, lines: bool = False) -> str:
    """The text without control characters (they could garble a terminal), on one line unless `lines`."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"The {what} couldn't be read.")
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = "".join(c if c.isprintable() or (lines and c == "\n") else " " for c in value).strip()
    if not lines:
        value = " ".join(value.split())
    if len(value) > limit:
        raise ValueError(f"Please keep the {what} to {limit:,} characters.")
    return value


def clean_message(sent: Mapping[str, Any]) -> Message:
    """What the form sent, tidied. Raises ValueError, with a message to show, if something's missing or too long."""
    kind = sent.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("Please choose what this is about.")
    message = Message(kind, _text(sent.get("headline"), "headline", MAX_HEADLINE),
                      _text(sent.get("details"), "description", MAX_DETAILS, lines=True),
                      _text(sent.get("page"), "page link", MAX_PAGE), _text(sent.get("email"), "email", MAX_EMAIL))
    if not message.headline:
        raise ValueError("Please add a headline.")
    if not message.details:
        raise ValueError("Please add a description.")
    if message.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", message.email):
        raise ValueError("That email address doesn't look right. Fix it, or leave it empty.")
    return message


class Feedback:
    def __init__(self, database: Database):
        self.database = database

    def save(self, message: Message, when: Optional[datetime] = None) -> None:
        now = (when or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
        with self.database.connect(SCHEMA) as db:
            db.execute("INSERT INTO feedback (sent_at, kind, headline, details, page, email, version)"
                       " VALUES (?, ?, ?, ?, ?, ?, ?)", (now, *message, __version__))

    def newest(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self.database.connect(SCHEMA) as db:
            return [dict(row) for row in db.execute("SELECT * FROM feedback ORDER BY id DESC LIMIT ?",
                                                    (limit,)).fetchall()]

    def delete(self, number: int) -> bool:
        with self.database.connect(SCHEMA) as db:
            return db.execute("DELETE FROM feedback WHERE id = ?", (number,)).rowcount > 0


def main(argv=None) -> None:
    """`tonalweb-feedback`: reads what people have sent."""
    parser = argparse.ArgumentParser(description="Read the messages sent from Tonal Planner's Feedback page.")
    parser.add_argument("--limit", type=int, default=20, help="how many to show, newest first (default: 20)")
    parser.add_argument("--delete", type=int, metavar="ID", help="delete one message for good")
    parser.add_argument("--file", help="a SQLite sign-in log to use (default: the database chosen in the settings)")
    args = parser.parse_args(argv)
    database = as_database(args.file, private=True) if args.file else default_usage_database()
    if database is None:
        parser.exit(1, "There's no database to keep messages in (TONALWEB_DATA_DIR=off).\n")
    feedback = Feedback(database)
    if args.delete is not None:
        if not feedback.delete(args.delete):
            parser.exit(1, f"There's no message {args.delete}.\n")
        print(f"Deleted message {args.delete}.")
        return
    messages = feedback.newest(max(1, args.limit))
    if not messages:
        print("No messages yet.")
    for m in messages:
        print(f"#{m['id']}  {KINDS.get(m['kind'], m['kind'])}  {m['sent_at']}  v{m['version']}")
        print(f"    {m['headline']}")
        for name in ("page", "email"):
            if m[name]:
                print(f"    {name.title()}: {m[name]}")
        print("\n".join("    " + line for line in m["details"].split("\n")) + "\n")


if __name__ == "__main__":
    main()
