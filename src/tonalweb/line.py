"""The line new people wait in when a lot of them arrive at once.

A first visit means reading someone's whole history from Tonal, the heaviest thing the site does. This counts the
people let in whose history hasn't finished loading. Once there are `limit` of them, anyone new waits at the sign-in
page until a spot opens. People who have been here before never wait, but a history they load counts.

A spot is held from the moment someone is let in, not from when their history starts, so people arriving together
can't all slip through. One that isn't used frees itself.

It's all in memory: the site runs as one process. After a restart, the sign-in pages just join again.
"""

import secrets
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Dict, Iterator, Optional

HOLD_SECONDS = 30        # for the next step: sending the sign-in, then asking for the history
SIGN_IN_SECONDS = 120    # while Tonal answers a sign-in, and after a failed one, to try again
SEEN_SECONDS = 15        # someone waiting who hasn't checked for this long doesn't hold up the people behind them
KEEP_SECONDS = 120       # ...and loses their place after this long (a locked phone stops checking)


@dataclass
class Spot:
    until: float     # frees itself then, unless a history is loading
    loads: int = 0


@dataclass
class Waiting:
    who: str
    seen: float


@dataclass
class Place:
    """Let in (no ticket), or waiting with this many people ahead."""
    ticket: Optional[str] = None
    ahead: int = 0

    @property
    def let_in(self) -> bool:
        return self.ticket is None


class NewUserLine:
    """`who` is any id that's the same for a person at sign-in and when they load their history. A `limit` of 0 turns
    the line off."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._spots: Dict[str, Spot] = {}
        self._waiting: Dict[str, Waiting] = {}   # by ticket, in order of arrival

    def _tidy(self) -> float:
        now = self._clock()
        for who in [w for w, spot in self._spots.items() if not spot.loads and spot.until <= now]:
            del self._spots[who]
        for ticket in [t for t, w in self._waiting.items() if w.seen <= now - KEEP_SECONDS]:
            del self._waiting[ticket]
        return now

    def ask(self, who: str, limit: int) -> Place:
        """Someone new wants to sign in: they're let in, or join the end of the line (or keep their place in it)."""
        with self._lock:
            now = self._tidy()
            ticket = next((t for t, w in self._waiting.items() if w.who == who), None)
            if ticket is None:
                ticket = secrets.token_urlsafe(16)
                self._waiting[ticket] = Waiting(who, now)
            return self._place(ticket, limit, now)

    def check(self, ticket: str, limit: int) -> Optional[Place]:
        """How someone waiting is getting on. None if they've lost their place and should ask again."""
        with self._lock:
            now = self._tidy()
            return self._place(ticket, limit, now) if ticket in self._waiting else None

    def _place(self, ticket: str, limit: int, now: float) -> Place:
        me = self._waiting[ticket]
        me.seen = now
        ahead = []
        for other, waiting in self._waiting.items():
            if other == ticket:
                break
            ahead.append(waiting)
        here = sum(w.seen > now - SEEN_SECONDS for w in ahead)
        if limit <= 0 or me.who in self._spots or len(self._spots) + here < limit:
            del self._waiting[ticket]
            self._hold(me.who, HOLD_SECONDS, now)
            return Place()
        return Place(ticket, len(ahead))

    def leave(self, ticket: str) -> None:
        with self._lock:
            self._waiting.pop(ticket, None)

    def hold(self, who: str, seconds: float) -> None:
        """Keeps the spot of someone already let in for this much longer. Nothing if they don't have one."""
        with self._lock:
            now = self._tidy()
            if who in self._spots:
                self._hold(who, seconds, now)

    def _hold(self, who: str, seconds: float, now: float) -> None:
        self._spots.setdefault(who, Spot(now)).until = now + seconds

    @contextmanager
    def loading(self, who: str) -> Iterator[None]:
        """Counts this person while their history loads, whether or not they came through the line."""
        with self._lock:
            self._spots.setdefault(who, Spot(self._clock())).loads += 1
        try:
            yield
        finally:
            with self._lock:
                spot = self._spots[who]
                spot.loads -= 1
                if not spot.loads:
                    del self._spots[who]

    def counts(self) -> Dict[str, int]:
        with self._lock:
            self._tidy()
            return {"in": len(self._spots), "waiting": len(self._waiting)}
