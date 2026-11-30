"""Limits for a public demo, so a shared link cannot run up the speech, voice and model bill.

    DEMO_MAX_PER_HOUR=120    messages one visitor may send in any hour (0 = no limit, the default)
    DEMO_MAX_PER_DAY=300     messages everyone together may send per day, IST (0 = no limit)
    DEMO_MAX_SAMPLES_PER_HOUR=60   new sample books ("New rider") one visitor may make in an hour (0 = no limit).
                             Counted apart from messages: a sample book costs no speech or model call, so trying
                             riders must never use up the messages a visitor came to send.

Kept in memory: a restart clears the counts, which is fine for a demo. A visitor is told apart by IP address
(the first X-Forwarded-For entry behind a proxy such as Hugging Face's). That can be spoofed, which is why the
daily cap exists: it bounds the spend whatever a visitor claims to be.
"""
import os
import threading
import time
from collections import deque

from app.core.dates import now_ist

SAMPLES = ("You have tried many new riders in the last hour. Please carry on with this one, or try again "
           "a little later.")
HOURLY = ("This is a public demo, and you have sent the most messages allowed in an hour. "
          "Please try again a little later.")
DAILY = ("The public demo has reached today's message limit. Please try again tomorrow, or run Munshi "
         "yourself: see the README.")
MAX_VISITORS = 10_000          # bounded memory: the oldest visitors are forgotten first


class Limiter:
    def __init__(self, per_hour: int = 0, per_day: int = 0, clock=time.monotonic, today=lambda: now_ist().date()):
        self.per_hour, self.per_day = per_hour, per_day
        self.clock, self.today = clock, today
        self.lock = threading.Lock()
        self.visits: dict[str, deque] = {}
        self.day, self.used_today = None, 0

    @classmethod
    def from_env(cls) -> "Limiter":
        def num(name):
            try:
                return max(0, int(os.getenv(name, "0") or 0))
            except ValueError:
                return 0
        return cls(num("DEMO_MAX_PER_HOUR"), num("DEMO_MAX_PER_DAY"))

    @classmethod
    def samples_from_env(cls) -> "Limiter":
        try:
            per_hour = max(0, int(os.getenv("DEMO_MAX_SAMPLES_PER_HOUR", "0") or 0))
        except ValueError:
            per_hour = 0
        return cls(per_hour=per_hour)

    @property
    def active(self) -> bool:
        return bool(self.per_hour or self.per_day)

    def check(self, visitor: str) -> str | None:
        """Count one message. Returns None when allowed, or the reason it is not (nothing is counted then)."""
        if not self.active:
            return None
        with self.lock:
            day = self.today()
            if day != self.day:
                self.day, self.used_today = day, 0
            if self.per_day and self.used_today >= self.per_day:
                return DAILY
            now = self.clock()
            seen = self.visits.pop(visitor, deque())          # re-inserted below: most recent last
            while seen and now - seen[0] >= 3600:
                seen.popleft()
            if self.per_hour and len(seen) >= self.per_hour:
                self.visits[visitor] = seen
                return HOURLY
            seen.append(now)
            self.visits[visitor] = seen
            self.used_today += 1
            while len(self.visits) > MAX_VISITORS:
                self.visits.pop(next(iter(self.visits)))
            return None


def visitor_of(request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
