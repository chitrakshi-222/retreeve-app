"""A tiny per-user rate limiter for expensive AI endpoints.

It lives in the memory of one server process, which is fine for a small app
(with several worker processes the limit is applied per process).
"""
import time
from collections import defaultdict, deque
from functools import wraps

from flask import g, jsonify

_hits = defaultdict(deque)


def rate_limit(bucket: str, max_calls: int, per_seconds: int):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key = (bucket, g.current_user.id)
            now = time.monotonic()
            q = _hits[key]
            while q and now - q[0] > per_seconds:
                q.popleft()
            if len(q) >= max_calls:
                return jsonify(error="You are doing that too often. Please wait a little and try again."), 429
            q.append(now)
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def reset_all():
    """Used by tests."""
    _hits.clear()
