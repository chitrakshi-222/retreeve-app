from datetime import timedelta

from flask import Blueprint, g, jsonify, request

from ..extensions import db
from ..models.base import utc_now
from ..models.learning import (
    LearningActivity, MasteryEvent, Recommendation, RecommendationFeedback,
    ReviewSession, Topic, TopicPrerequisite,
)
from ..models.quiz import Quiz
from ..services.mastery_service import would_create_cycle
from ..services.spaced_repetition import compute_review_update
from ..utils.permissions import login_required, owned_or_404
from ..utils.validators import escape_like, json_body, parse_iso

bp = Blueprint("topics", __name__, url_prefix="/api/topics")
MAX_NOTES_CHARS = 200_000


def _err(message, status=400):
    return jsonify(error=message), status


@bp.get("")
@login_required
def list_topics():
    query = Topic.query.filter_by(user_id=g.current_user.id)
    q = (request.args.get("q") or "").strip()
    if q:
        query = query.filter(Topic.title.ilike(f"%{escape_like(q)}%", escape="\\"))
    status = (request.args.get("status") or "").strip()
    if status:
        query = query.filter_by(status=status)
    topics = query.order_by(Topic.created_at.asc()).all()
    return jsonify(documents=[t.to_dict() for t in topics], total=len(topics))


@bp.post("")
@login_required
def create_topic():
    data = json_body()
    title = str(data.get("title", "")).strip()
    if not title or len(title) > 200:
        return _err("Please enter a topic title (up to 200 characters).")
    now = utc_now()
    topic = Topic(
        user_id=g.current_user.id,
        title=title,
        notes=str(data.get("notes", ""))[:MAX_NOTES_CHARS],
        status=str(data.get("status") or "learning")[:20],
        last_reviewed_at=parse_iso(data.get("lastReviewedAt")) or now,
        next_review_date=parse_iso(data.get("nextReviewAt")) or now + timedelta(days=1),
        test_results=[],
    )
    db.session.add(topic)
    db.session.commit()
    return jsonify(topic.to_dict()), 201


@bp.get("/<topic_id>")
@login_required
def get_topic(topic_id):
    return jsonify(owned_or_404(Topic, topic_id).to_dict())


@bp.patch("/<topic_id>")
@login_required
def update_topic(topic_id):
    topic = owned_or_404(Topic, topic_id)
    data = json_body()
    if "title" in data:
        title = str(data["title"]).strip()
        if not title or len(title) > 200:
            return _err("Please enter a topic title (up to 200 characters).")
        topic.title = title
    if "notes" in data:
        topic.notes = str(data["notes"])[:MAX_NOTES_CHARS]
    if "status" in data:
        topic.status = str(data["status"])[:20] or topic.status
    if "important" in data:
        topic.important = bool(data["important"])
    if "weak_areas" in data:
        topic.weak_areas = str(data["weak_areas"])[:2000]
    if "last_reviewed_at" in data and parse_iso(data["last_reviewed_at"]):
        topic.last_reviewed_at = parse_iso(data["last_reviewed_at"])
    if "next_review_date" in data and parse_iso(data["next_review_date"]):
        topic.next_review_date = parse_iso(data["next_review_date"])
    db.session.commit()
    return jsonify(topic.to_dict())


@bp.delete("/<topic_id>")
@login_required
def delete_topic(topic_id):
    topic = owned_or_404(Topic, topic_id)
    uid = g.current_user.id
    # delete / detach everything that points to this topic (order matters for PostgreSQL)
    RecommendationFeedback.query.filter_by(user_id=uid, topic_id=topic.id).delete(synchronize_session=False)
    Recommendation.query.filter_by(user_id=uid, topic_id=topic.id).delete(synchronize_session=False)
    TopicPrerequisite.query.filter(
        (TopicPrerequisite.topic_id == topic.id) | (TopicPrerequisite.prerequisite_id == topic.id)
    ).delete(synchronize_session=False)
    ReviewSession.query.filter_by(user_id=uid, topic_id=topic.id).delete(synchronize_session=False)
    MasteryEvent.query.filter_by(user_id=uid, topic_id=topic.id).delete(synchronize_session=False)
    LearningActivity.query.filter_by(user_id=uid, topic_id=topic.id).update({"topic_id": None}, synchronize_session=False)
    Quiz.query.filter_by(user_id=uid, topic_id=topic.id).update({"topic_id": None}, synchronize_session=False)
    db.session.delete(topic)
    db.session.commit()
    return jsonify(ok=True)


# ---------- notes ----------

@bp.get("/<topic_id>/notes")
@login_required
def get_notes(topic_id):
    topic = owned_or_404(Topic, topic_id)
    return jsonify(notes=topic.notes or "", topic=topic.to_dict())


@bp.put("/<topic_id>/notes")
@login_required
def save_notes(topic_id):
    topic = owned_or_404(Topic, topic_id)
    topic.notes = str(json_body().get("notes", ""))[:MAX_NOTES_CHARS]
    db.session.commit()
    return jsonify(topic.to_dict())


# ---------- spaced repetition ----------

@bp.post("/<topic_id>/review")
@login_required
def review_topic(topic_id):
    topic = owned_or_404(Topic, topic_id)
    status = json_body().get("status")
    update = compute_review_update(
        ease_factor=topic.ease_factor,
        interval=topic.interval_days,
        repetition_count=topic.repetition_count,
        next_review_date=topic.next_review_date and _utc(topic.next_review_date),
        now=utc_now(),
        status=str(status)[:20] if status else None,
    )
    for key, value in update.items():
        setattr(topic, key, value)
    db.session.add(LearningActivity(user_id=g.current_user.id, topic_id=topic.id, activity_type="review"))
    db.session.commit()
    return jsonify(topic.to_dict())


def _utc(dt):
    from ..models.base import as_utc
    return as_utc(dt)


# ---------- prerequisites (the topic graph) ----------

def _prereq_list(topic):
    rows = TopicPrerequisite.query.filter_by(user_id=g.current_user.id, topic_id=topic.id).all()
    ids = [r.prerequisite_id for r in rows]
    titles = {t.id: t.title for t in Topic.query.filter(Topic.id.in_(ids)).all()} if ids else {}
    return [{"id": i, "title": titles.get(i, "?")} for i in ids]


@bp.get("/<topic_id>/prerequisites")
@login_required
def list_prerequisites(topic_id):
    return jsonify(prerequisites=_prereq_list(owned_or_404(Topic, topic_id)))


@bp.post("/<topic_id>/prerequisites")
@login_required
def add_prerequisite(topic_id):
    topic = owned_or_404(Topic, topic_id)
    prereq_id = str(json_body().get("prerequisite_id", ""))
    prereq = owned_or_404(Topic, prereq_id)
    edges = [(e.topic_id, e.prerequisite_id)
             for e in TopicPrerequisite.query.filter_by(user_id=g.current_user.id).all()]
    if (topic.id, prereq.id) in edges:
        return jsonify(prerequisites=_prereq_list(topic))
    if would_create_cycle(edges, topic.id, prereq.id):
        return _err("That would create a loop (a topic cannot depend on itself, directly or indirectly).")
    db.session.add(TopicPrerequisite(user_id=g.current_user.id, topic_id=topic.id, prerequisite_id=prereq.id))
    db.session.commit()
    return jsonify(prerequisites=_prereq_list(topic)), 201


@bp.delete("/<topic_id>/prerequisites/<prereq_id>")
@login_required
def remove_prerequisite(topic_id, prereq_id):
    topic = owned_or_404(Topic, topic_id)
    TopicPrerequisite.query.filter_by(user_id=g.current_user.id, topic_id=topic.id,
                                      prerequisite_id=prereq_id).delete(synchronize_session=False)
    db.session.commit()
    return jsonify(prerequisites=_prereq_list(topic))
