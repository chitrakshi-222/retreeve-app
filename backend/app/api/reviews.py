"""The simple AI test on a topic page (generate -> submit -> weaknesses -> points)."""
import math
import re

from flask import Blueprint, g, jsonify

from ..extensions import db
from ..models.base import as_utc, iso, utc_now
from ..models.learning import ReviewSession, Topic, UserProgress
from ..services.learning_data import record_mastery_event
from ..services.quiz_generation_service import generate_questions
from ..services.spaced_repetition import js_round, next_review_after_test
from ..utils.permissions import login_required, owned_or_404
from ..utils.rate_limit import rate_limit
from ..utils.validators import json_body

bp = Blueprint("reviews", __name__, url_prefix="/api")

GENERAL_COUNTS = {"easy": 1, "medium": 3, "hard": 1}
WEAKNESS_COUNTS = {"easy": 1, "medium": 3, "hard": 1}


def _public_questions(questions):
    """What the browser may see BEFORE submitting: never the answers."""
    return [{"id": q["id"], "question": q["question"], "options": q["options"]} for q in questions]


def _is_correct(given, question):
    if not isinstance(given, str):
        return False
    g_ = given.strip()
    if g_ == question["answer"]:
        return True
    # the weakness-test screen sends a letter (a-d)
    if re.fullmatch(r"[a-dA-D]", g_):
        return question["options"]["abcd".index(g_.lower())] == question["answer"]
    return False


def _make_session(topic, test_type, weakness=None):
    questions = generate_questions(topic.title, GENERAL_COUNTS, objective=weakness)
    # keep 5 questions for a quick test (a mix of levels)
    questions = questions[:5] if len(questions) <= 5 else _pick_mix(questions)
    for i, q in enumerate(questions, 1):
        q["id"] = f"q{i}"
    from flask import current_app
    session = ReviewSession(
        user_id=g.current_user.id, topic_id=topic.id, questions=questions, answers={},
        test_type=test_type, target_weakness=(weakness or None), status="pending",
        model=current_app.config.get("LLM_MODEL"),
    )
    db.session.add(session)
    db.session.commit()
    return session, questions


def _pick_mix(questions):
    """From a larger pool, take 1 easy, 3 medium, 1 hard where possible (fill with the rest)."""
    chosen = []
    for level, n in (("easy", 1), ("medium", 3), ("hard", 1)):
        chosen += [q for q in questions if q["difficulty"] == level][:n]
    for q in questions:
        if len(chosen) >= 5:
            break
        if q not in chosen:
            chosen.append(q)
    return chosen[:5]


@bp.post("/topics/<topic_id>/tests")
@login_required
@rate_limit("ai_test", 20, 600)
def generate_test(topic_id):
    topic = owned_or_404(Topic, topic_id)
    data = json_body()
    weakness = str(data.get("weakness", "")).strip()[:200] or None
    test_type = "weakness" if weakness else "general"
    session, questions = _make_session(topic, test_type, weakness)
    body = {"sessionId": session.id, "topicId": topic.id, "questions": _public_questions(questions)}
    if weakness:
        body["weakness"] = weakness
    return jsonify(body), 201


@bp.post("/tests/<session_id>/submit")
@login_required
def submit_test(session_id):
    session = owned_or_404(ReviewSession, session_id)
    if session.status == "completed":
        return jsonify(error="This test was already submitted."), 409
    answers = json_body().get("answers")
    answers = answers if isinstance(answers, dict) else {}
    questions = session.questions or []

    correct = 0
    missed_concepts = []
    for q in questions:
        if _is_correct(answers.get(q["id"]), q):
            correct += 1
        elif q["concept"] not in missed_concepts:
            missed_concepts.append(q["concept"])
    total = len(questions)
    score = js_round(correct / total * 100) if total else 0
    weaknesses = ", ".join(missed_concepts[:5]).replace(",,", ",")

    days = 7 if score >= 80 else 3 if score >= 50 else 1
    now = utc_now()
    next_review = next_review_after_test(days, now)

    points = 0
    if session.test_type == "weakness" and score > 50:
        points = math.floor(score / 10) * 5

    session.answers = {k: str(v) for k, v in answers.items()}
    session.score = score
    session.weaknesses = weaknesses
    session.recommended_next_review_at = next_review
    session.status = "completed"
    session.points_earned = points
    session.points_claimable = points

    record_mastery_event(g.current_user.id, session.topic_id, "test", correct / total if total else 0, total, session.id)

    if session.test_type == "general":  # same effect the old app had after a normal test
        topic = Topic.query.filter_by(id=session.topic_id, user_id=g.current_user.id).first()
        if topic:
            topic.test_results = list(topic.test_results or []) + [score]
            topic.weak_areas = weaknesses
            topic.last_reviewed_at = now
            topic.next_review_date = next_review_after_test(topic.interval_days, now)
            topic.repetition_count = (topic.repetition_count or 0) + 1
    db.session.commit()

    return jsonify({
        "score": score,
        "weaknesses": weaknesses,
        "nextReviewDate": iso(next_review),
        "pointsEarned": points,
        "pointsClaimable": points,
        "isWeaknessTest": session.test_type == "weakness",
        "targetWeakness": session.target_weakness,
        "sessionId": session.id,
        # revealed only now, after the answers are locked in
        "correctAnswers": {q["id"]: q["answer"] for q in questions},
        "explanations": {q["id"]: q.get("explanation", "") for q in questions},
    })


@bp.post("/tests/<session_id>/claim")
@login_required
def claim_points(session_id):
    session = owned_or_404(ReviewSession, session_id)
    if session.points_claimable <= 0:
        return jsonify(error="No points available to claim for this session."), 400
    # one atomic UPDATE: if two clicks arrive together, only one can win
    changed = ReviewSession.query.filter_by(id=session.id, user_id=g.current_user.id, points_claimed=False).update(
        {"points_claimed": True, "points_claimed_at": utc_now()}, synchronize_session=False)
    if not changed:
        db.session.rollback()
        return jsonify(error="Points have already been claimed for this session."), 409
    progress = db.session.get(UserProgress, g.current_user.id)
    if progress is None:
        progress = UserProgress(user_id=g.current_user.id, total_points=0)
        db.session.add(progress)
    progress.total_points = (progress.total_points or 0) + session.points_claimable
    db.session.commit()
    return jsonify(pointsClaimed=session.points_claimable, sessionId=session.id, totalPoints=progress.total_points)


@bp.get("/progress")
@login_required
def progress():
    p = db.session.get(UserProgress, g.current_user.id)
    return jsonify(total_points=(p.total_points if p else 0))


@bp.get("/weaknesses")
@login_required
def weaknesses():
    from flask import request
    query = ReviewSession.query.filter_by(user_id=g.current_user.id, status="completed")
    topic_id = request.args.get("topic_id")
    if topic_id:
        query = query.filter_by(topic_id=topic_id)
    found = {}
    for s in query.order_by(ReviewSession.created_at.asc()).all():
        if not (s.weaknesses or "").strip():
            continue
        for raw in s.weaknesses.split(", "):
            name = raw.strip()
            if not name:
                continue
            w = found.setdefault(name, {"weakness": name, "count": 0, "topicId": s.topic_id,
                                        "lastSeen": iso(s.created_at), "averageScore": 0,
                                        "totalScore": 0, "sessionCount": 0})
            w["count"] += 1
            w["totalScore"] += s.score or 0
            w["sessionCount"] += 1
            w["averageScore"] = js_round(w["totalScore"] / w["sessionCount"])
            w["lastSeen"] = iso(s.created_at)
    return jsonify(weaknesses=sorted(found.values(), key=lambda w: w["count"], reverse=True))
