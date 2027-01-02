"""Simple per-user rate limit for the expensive endpoints (AI, photo work, backup).

It lives in this server's memory, so it resets when the server restarts or sleeps. That is enough to stop a stuck button or a runaway
loop from burning the free AI allowance; it is not a defence against a determined attacker (login is still required for every call).
"""
import threading
import time

LIMITS = {          # bucket: (calls, seconds)
    'ai': (40, 3600), 'photos': (60, 3600), 'styles': (20, 3600), 'backup': (10, 3600),
}
_HITS = {}
_LOCK = threading.Lock()


class RateLimited(Exception):
    def __init__(self, wait):
        super().__init__('Too many requests. Try again in %d minute(s).' % max(1, (wait + 59) // 60))
        self.wait = wait


def check(user_id, bucket, now=None):
    calls, secs = LIMITS[bucket]
    now = time.time() if now is None else now
    with _LOCK:
        hits = [t for t in _HITS.get((user_id, bucket), []) if now - t < secs]
        if len(hits) >= calls:
            _HITS[(user_id, bucket)] = hits
            raise RateLimited(int(secs - (now - hits[0])))
        hits.append(now)
        _HITS[(user_id, bucket)] = hits


def reset():
    with _LOCK:
        _HITS.clear()
