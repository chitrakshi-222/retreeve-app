"""Glue between the database and the pure mastery / recommendation logic."""
from collections import defaultdict
from datetime import timedelta

from ..extensions import db
from ..models.base import as_utc, iso, utc_now
from ..models.learning import MasteryEvent, Notification, Topic, TopicPrerequisite
from .mastery_service import compute_mastery


def load_context(user_id, now=None, config=None):
    """Read everything needed to judge a learner's knowledge in one go."""
    now = now or utc_now()
    topics = Topic.query.filter_by(user_id=user_id).order_by(Topic.created_at.asc()).all()
    edges = [(e.topic_id, e.prerequisite_id) for e in TopicPrerequisite.query.filter_by(user_id=user_id).all()]
    events_by_topic = defaultdict(list)
    for e in MasteryEvent.query.filter_by(user_id=user_id).all():
        events_by_topic[e.topic_id].append({
            "score": e.score, "n_items": e.n_items, "source": e.source,
            "created_at": as_utc(e.created_at), "ref_id": e.ref_id,
        })
    infos = {t.id: compute_mastery(events_by_topic.get(t.id, []), now, config) for t in topics}
    return {"now": now, "topics": topics, "edges": edges, "events_by_topic": events_by_topic, "infos": infos}


def record_mastery_event(user_id, topic_id, source, score, n_items, ref_id=None):
    if not topic_id or n_items <= 0:
        return None
    event = MasteryEvent(user_id=user_id, topic_id=topic_id, source=source,
                         score=max(0.0, min(1.0, score)), n_items=n_items, ref_id=ref_id)
    db.session.add(event)
    return event


def info_to_json(info):
    if info is None:
        return None
    out = dict(info)
    out["last_assessed_at"] = iso(info["last_assessed_at"])
    return out


def ensure_due_notification(user_id, now=None):
    """Create at most one 'topics are due' notification per day."""
    now = now or utc_now()
    due = Topic.query.filter(Topic.user_id == user_id, Topic.next_review_date <= now).count()
    if not due:
        return
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    already = Notification.query.filter(
        Notification.user_id == user_id, Notification.kind == "due", Notification.created_at >= start_of_day
    ).first()
    if already:
        return
    word = "topic is" if due == 1 else "topics are"
    db.session.add(Notification(user_id=user_id, kind="due", message=f"{due} {word} due for review today."))
    db.session.commit()


def next_day(now, days):
    return now + timedelta(days=days)
