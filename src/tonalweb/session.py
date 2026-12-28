"""
The sign-in session, kept only in an encrypted, HTTP-only cookie in the user's browser.

The server stores nothing about a session. The cookie holds the Tonal ID token (which
expires on its own, a few hours after sign-in), the Tonal user ID, the first name and the
person's settings (users.py), encrypted with a key only the server knows. No password and no refresh token is ever
put in it.
"""

import base64
import hashlib
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

COOKIE_NAME = "tw_session"
logger = logging.getLogger(__name__)


@dataclass
class Session:
    token: str
    user_id: str
    first_name: str
    expires_at: float
    email_hash: Optional[str] = None      # their row in the users table; None if there's nowhere to keep settings
    display_name: Optional[str] = None
    save_local_history: Optional[bool] = None   # None: not known, so nothing is saved or deleted
    privacy_notice: bool = False          # still to be shown the notice that the privacy page changed

    @property
    def name(self) -> str:
        return self.display_name or self.first_name

    @property
    def signed_in_id(self) -> str:
        """Different for each sign-in, so a page can tell whether it has checked for new workouts since this one."""
        return str(int(self.expires_at))

    @property
    def seconds_left(self) -> int:
        return max(0, int(self.expires_at - time.time()))


class SessionCodec:
    """Encrypts and decrypts Session cookies."""

    def __init__(self, secret: Optional[str] = None):
        secret = secret if secret is not None else os.getenv("TONALWEB_SECRET_KEY")
        if not secret:
            logger.warning(
                "TONALWEB_SECRET_KEY is not set; using a random key. Everyone is signed out "
                "whenever the server restarts."
            )
            secret = secrets.token_urlsafe(32)
        key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
        self._fernet = Fernet(key)

    def encode(self, session: Session) -> str:
        payload = json.dumps({
            "t": session.token,
            "u": session.user_id,
            "n": session.first_name,
            "e": session.expires_at,
            "h": session.email_hash,
            "d": session.display_name,
            "s": session.save_local_history,
            "p": session.privacy_notice,
        })
        return self._fernet.encrypt(payload.encode()).decode()

    def decode(self, value: Optional[str]) -> Optional[Session]:
        """Returns the session, or None if the cookie is missing, tampered with or expired."""
        if not value:
            return None
        try:
            data = json.loads(self._fernet.decrypt(value.encode()))
            session = Session(token=data["t"], user_id=data["u"], first_name=data["n"], expires_at=float(data["e"]),
                              email_hash=data.get("h"), display_name=data.get("d"),
                              save_local_history=data.get("s"), privacy_notice=bool(data.get("p")))
        except (InvalidToken, ValueError, KeyError, TypeError):
            return None
        if session.expires_at <= time.time():
            return None
        return session
