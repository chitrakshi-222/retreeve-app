"""Feature A: explainable 'what next?' recommendations, feedback and activity tracking."""
from collections import defaultdict

from flask import Blueprint, g, jsonify, request

from ..extensions import db
from ..models.base import as_utc, utc_now
from ..models.learning import LearningActivity, Recommendation, RecommendationFeedback, Topic
from ..services.learning_data import load_context
from ..services.recommendation_service import score_topics
from ..utils.permissions import login_required, owned_or_404
from ..utils.validators import clamp_int, json_body

bp = Blueprint("recommendations", __name__, url_prefix="/api")

FEEDBACK_ACTIONS = {"start", "saved", "not_relevant", "completed"}
ACTIVITY_TYPES = {"study", "review", "reading", "practice"}


@bp.get("/recommendations")
@login_required
def recommendations():
    uid = g.current_user.id
    limit = clamp_int(request.args.get("limit"), 1, 20, 5)
    ctx = load_context(uid)
    if not ctx["topics"]:
        return jsonify(recommendations=[], message="Add a topic to start getting recommendations.")

    feedback = defaultdict(list)
    for f in RecommendationFeedback.query.filter_by(user_id=uid).order_by(RecommendationFeedback.created_at.asc()).all():
        feedback[f.topic_id].append({"action": f.action, "created_at": as_utc(f.created_at)})

    topics = [{
        "id": t.id, "title": t.title, "status": t.status, "important": t.important,
        "next_review_date": as_utc(t.next_review_date),
    } for t in ctx["topics"]]
    scored = score_topics(topics, ctx["edges"], ctx["infos"], ctx["events_by_topic"], feedback, ctx["now"], top_k=limit)

    # keep a row per recommended topic so feedback has something to point at
    existing = {r.topic_id: r for r in Recommendation.query.filter_by(user_id=uid).all()}
    for item in scored:
        row = existing.get(item["topic_id"])
        if row is None:
            row = Recommendation(user_id=uid, topic_id=item["topic_id"])
            db.session.add(row)
        row.score, row.reason, row.components = item["score"], item["reason"], item["components"]
    db.session.commit()
    ids = {r.topic_id: r.id for r in Recommendation.query.filter_by(user_id=uid).all()}
    for item in scored:
        item["id"] = ids.get(item["topic_id"])
    return jsonify(recommendations=scored)


@bp.post("/recommendations/<rec_id>/feedback")
@login_required
def recommendation_feedback(rec_id):
    rec = owned_or_404(Recommendation, rec_id)
    action = str(json_body().get("action", ""))
    if action not in FEEDBACK_ACTIONS:
        return jsonify(error="Unknown action."), 400
    db.session.add(RecommendationFeedback(user_id=g.current_user.id, topic_id=rec.topic_id,
                                          recommendation_id=rec.id, action=action))
    if action in ("start", "completed"):
        db.session.add(LearningActivity(user_id=g.current_user.id, topic_id=rec.topic_id,
                                        activity_type=f"recommendation_{action}"))
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/activity")
@login_required
def log_activity():
    data = json_body()
    activity_type = str(data.get("activity_type", ""))
    if activity_type not in ACTIVITY_TYPES:
        return jsonify(error="Unknown activity type."), 400
    topic_id = data.get("topic_id")
    if topic_id:
        owned_or_404(Topic, str(topic_id))
    db.session.add(LearningActivity(
        user_id=g.current_user.id, topic_id=topic_id or None, activity_type=activity_type,
        duration_seconds=clamp_int(data.get("duration_seconds"), 0, 86400, None) if data.get("duration_seconds") is not None else None,
    ))
    db.session.commit()
    return jsonify(ok=True), 201
