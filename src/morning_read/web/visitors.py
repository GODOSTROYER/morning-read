"""What a visitor sends, and what is remembered of it.

A session lives in memory for one hour, however often it is used, and holds one person's edited answers.
Nothing in it is written down or logged. A page of an edited session carries a token that is good
for that page's address once: asking for the same address again is a reload, and a reload is a
clean start. From then on that token, and every older one, gives a clean start wherever it is
used. Only tokens that were given out are good.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import RLock, Timer
from typing import Any, Final
from urllib.parse import parse_qs

from fastapi import Request
from starlette.exceptions import HTTPException

from morning_read.prefs.state import Preferences

HOUR: Final = 3600.0
MINUTE: Final = 60.0
POSTS_A_MINUTE: Final = 30
MAX_SESSIONS: Final = 500
MAX_CLIENTS: Final = 10_000
MAX_BODY: Final = 400_000
"""Bytes. 20,000 characters take at most 240,000 when a form sends them."""
DOUBLE_CLICK: Final = 2.0
_CONTROL: Final = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")

Clock = Callable[[], float]
Body = Mapping[str, tuple[str, ...]]
log = logging.getLogger("morning_read.web")


class TooLong(ValueError):
    """More than any form here may send."""


@contextmanager
def quiet_errors(message: str, status: int = 422) -> Iterator[None]:
    """An error raised while a visitor's words are at hand may repeat them. So only its kind is
    logged, and the visitor gets a plain message."""
    try:
        yield
    except HTTPException:
        raise
    except Exception as error:
        log.error("a visitor's text could not be handled: %s", type(error).__name__)
        raise HTTPException(status, message) from None


# --------------------------------------------------------------------------------------
# Bodies
# --------------------------------------------------------------------------------------


def clean(text: str) -> str:
    """The text with plain line ends and without characters that have no meaning on a page."""
    return _CONTROL.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n"))


async def read_body(request: Request) -> dict[str, tuple[str, ...]]:
    """The fields of a form or of a JSON object. Anything else has no fields."""
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            raise TooLong
    text = raw.decode("utf-8", "replace")
    kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    try:
        if kind == "application/json":
            given = json.loads(text)
            pairs = given.items() if isinstance(given, dict) else ()
            return {
                str(name): tuple(clean(str(v)) for v in (value if isinstance(value, list) else [value]))
                for name, value in pairs
                if isinstance(value, str | int | float | list)
            }  # fmt: skip
        if kind == "application/x-www-form-urlencoded":
            fields = parse_qs(text, keep_blank_values=True, max_num_fields=100)
            return {clean(name): tuple(map(clean, values)) for name, values in fields.items()}
    except (ValueError, RecursionError):
        pass
    return {}


def first(body: Body, name: str) -> str:
    return next(iter(body.get(name, ())), "")


def wants_page(request: Request) -> bool:
    """A browser asks for a page. Anything else gets JSON."""
    return "text/html" in request.headers.get("accept", "")


# --------------------------------------------------------------------------------------
# How often
# --------------------------------------------------------------------------------------


@dataclass
class Limiter:
    """At most so many posts in any minute from one address."""

    posts_a_minute: int
    clock: Clock
    _seen: OrderedDict[str, deque[float]] = field(default_factory=OrderedDict)

    def allows(self, client: str) -> bool:
        now = self.clock()
        times = self._seen.setdefault(client, deque())
        self._seen.move_to_end(client)
        while len(self._seen) > MAX_CLIENTS:
            self._seen.popitem(last=False)
        while times and times[0] <= now - MINUTE:
            times.popleft()
        if len(times) >= self.posts_a_minute:
            return False
        times.append(now)
        return True


# --------------------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------------------


@dataclass
class Session:
    key: str
    person_id: str
    prefs: Preferences
    began: float
    page: int = 0
    """How many pages were made. Each carries its own number in its links."""
    spent: int = 0
    """Tokens up to this page number were used by a reload and are good no more."""
    last_seen: tuple[str, str] | None = None
    """The page number and address asked for last."""
    last_sent: tuple[str, float] | None = None
    steps: int = 0
    """How many changes can be taken back."""
    asked: dict[tuple[str, ...], int] = field(default_factory=dict)
    """The morning on which each change that waits was asked about."""
    recorded: set[str] = field(default_factory=set)
    """The examples already sent. They are not offered again, since some tell a private reason."""
    reply: Any = None
    """What to say on the next page, once."""
    week: Any = None
    """The week that goes with the answers as they are, or None when it must be worked out."""
    lock: RLock = field(default_factory=RLock, repr=False, compare=False)
    """Held while this session is changed or shown, so that one visitor holds up nobody else."""


@dataclass
class Sessions:
    clock: Clock
    kept: OrderedDict[str, Session] = field(default_factory=OrderedDict)
    lock: RLock = field(default_factory=RLock, repr=False)
    """Pages are made in several threads."""
    _alarm: Timer | None = field(default=None, repr=False)

    def forget(self) -> None:
        """Drop every session that began an hour ago or earlier."""
        with self.lock:
            over = self.clock() - HOUR
            while self.kept and next(iter(self.kept.values())).began <= over:
                self.kept.popitem(last=False)
            if not self.kept:
                self._stop()

    def _stop(self) -> None:
        if self._alarm is not None:
            self._alarm.cancel()
            self._alarm = None

    def close(self) -> None:
        """When the app stops: drop every session, and the timer with them."""
        with self.lock:
            self.kept.clear()
            self._stop()

    def _later(self) -> None:
        """Forget also when nobody asks for anything any more."""

        def due() -> None:
            with self.lock:
                if self._alarm is not alarm:
                    return  # Stopped, or replaced, while this one waited for the lock.
                self._alarm = None
                self.forget()
                if self.kept:
                    self._later()

        if self._alarm is None and self.kept:
            first = next(iter(self.kept.values()))
            wait = max(0.0, first.began + HOUR - self.clock())
            alarm = Timer(min(wait + 0.05, HOUR), due)
            alarm.daemon = True
            self._alarm = alarm
            alarm.start()

    def start(self, person_id: str, stored: Any) -> Session:
        with self.lock:
            session = Session(
                secrets.token_urlsafe(12), person_id, Preferences({person_id: tuple(stored)}),
                self.clock(),
            )  # fmt: skip
            self.kept[session.key] = session
            while len(self.kept) > MAX_SESSIONS:
                self.kept.popitem(last=False)
            self._later()
            return session

    def token(self, session: Session) -> str:
        """For the links and forms of one page."""
        session.page += 1
        return f"{session.key}.{session.page}"

    def _find(self, token: str, person_id: str) -> Session | None:
        """The session of a token that was given out and not spent by a reload."""
        self.forget()
        key, _, number = token.partition(".")
        session = self.kept.get(key)
        if session is None or session.person_id != person_id:
            return None
        if not (number.isascii() and number.isdigit()):
            return None
        if not session.spent < int(number) <= session.page:
            return None
        return session

    def visit(self, token: str, person_id: str, address: str) -> Session | None:
        """The session for a page, or None for a clean start: it is unknown, over, spent, or this is
        the address that was asked for last, which makes it a reload and spends the token."""
        session = self._find(token, person_id)
        asked = (token, address)
        if session is None:
            return None
        if session.last_seen == asked:
            session.spent = max(session.spent, int(token.partition(".")[2]))
            return None
        session.last_seen = asked
        return session

    def change(self, token: str, person_id: str) -> tuple[Session | None, bool]:
        """The session to change, and whether the same form was just sent twice."""
        session = self._find(token, person_id)
        if session is None:
            return None, False
        now, last = self.clock(), session.last_sent
        twice = last is not None and last[0] == token and now - last[1] < DOUBLE_CLICK
        session.last_sent = (token, now)
        return session, twice
