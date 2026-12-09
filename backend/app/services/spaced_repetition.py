"""Spaced-repetition rules (a faithful port of the old frontend `updateReviewData`).

Pure functions only: no database, no Flask. That makes them easy to test.
"""
import math
from datetime import timedelta

EASE_MIN = 1.3


def js_round(x: float) -> int:
    """JavaScript's Math.round (rounds .5 up). Python's round() rounds .5 to even."""
    return int(math.floor(x + 0.5))


def dummy_test_result(score: int, now):
    """Same rule as the old app: pass at 60+, next review in 7 days (80+) or 3 days."""
    return {
        "score": score,
        "pass": score >= 60,
        "recommended_next_review_at": now + timedelta(days=7 if score >= 80 else 3),
    }


def compute_review_update(
    *,
    ease_factor,
    interval,
    repetition_count,
    next_review_date,
    now,
    status=None,
    give_test=False,
    score=None,
):
    """Return the new spaced-repetition fields for a topic after a review.

    ease_factor is stored x100 (250 means 2.5), like the old database.
    """
    ease = (ease_factor or 250) / 100
    rep = repetition_count or 0
    new_interval = 1
    test_result = dummy_test_result(score or 50, now) if give_test else None

    if status:  # manual status override
        if status == "mastered":
            ease, new_interval, rep = 3.0, 30, 10
        elif status == "learning":
            ease, new_interval, rep = 2.0, 3, 3
        elif status == "forgotten":
            ease, new_interval, rep = 1.3, 1, 0
    else:  # automatic spaced repetition
        rep += 1
        if next_review_date and next_review_date < now:
            days_overdue = math.floor((now - next_review_date).total_seconds() / 86400)
            ease = max(EASE_MIN, ease - 0.2 * days_overdue)
            if days_overdue >= 7:
                status = "forgotten"

        if test_result:
            if test_result["pass"]:
                ease = max(EASE_MIN, ease + 0.1 + rep * 0.05)
            else:
                ease = max(EASE_MIN, ease - 0.2)
        else:
            ease = max(EASE_MIN, 2.5 + rep * 0.05)

        if rep == 1:
            new_interval = 1
        elif rep == 2:
            new_interval = 6
        else:
            new_interval = js_round((interval or 1) * ease)

    if test_result:
        if test_result["score"] < 40:
            next_review = now + timedelta(days=1)
        else:
            next_review = test_result["recommended_next_review_at"]
    else:
        next_review = now + timedelta(days=new_interval)

    if not status:
        if ease >= 3.0:
            status = "mastered"
        elif ease >= 2.0:
            status = "learning"
        else:
            status = "forgotten"

    return {
        "last_reviewed_at": now,
        "next_review_date": next_review,
        "ease_factor": js_round(ease * 100),
        "repetition_count": rep,
        "interval_days": new_interval,
        "status": status,
    }


def next_review_after_test(interval, now):
    """Used when a test result is appended to a topic: review again after `interval` days."""
    return now + timedelta(days=interval or 1)
