"""Feature D: quiz generation + adaptive testing.

How it works:
1. /quizzes/generate asks the AI for a POOL of questions at easy / medium / hard.
2. /quizzes/<id>/start creates an attempt and serves ONE question at a time.
3. After each answer the adaptive policy (services/adaptive_quiz_service.py) picks the next difficulty.
4. The correct answer is only revealed after the learner has answered that question.
5. When the quiz ends, the result becomes mastery evidence, which feeds gaps and recommendations.
"""
import math
import os
from collections import OrderedDict

from flask import Blueprint, g, jsonify
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models.base import iso, utc_now
from ..models.document import Document, DocumentChunk
from ..models.learning import LearningActivity, MasteryEvent, Topic
from ..models.quiz import Quiz, QuizAttempt, QuizQuestion, QuizResponse
from ..services.adaptive_quiz_service import LEVELS, next_difficulty, normalize_level, pick_next_question
from ..services.learning_data import record_mastery_event
from ..services.llm_service import get_llm
from ..services.mastery_service import classify, compute_mastery
from ..services.quiz_generation_service import generate_questions
from ..services.retrieval_service import rank_chunks, spread_sample
from ..utils.permissions import login_required, owned_or_404
from ..utils.rate_limit import rate_limit
from ..utils.validators import clamp_int, json_body

bp = Blueprint("quizzes", __name__, url_prefix="/api")

DIFFICULTY_WEIGHT = {"easy": 1.0, "medium": 1.5, "hard": 2.0}
CONCEPT_OK = 0.7  # at or above this accuracy a concept counts as "mastered" in the results


def _err(message, status=400):
    return jsonify(error=message), status


def _public_question(q, number, total):
    return {"id": q.id, "question": q.question, "choices": q.choices, "difficulty": q.difficulty,
            "number": number, "total": total}


# ------------------------------------------------------------------ generate / list

@bp.post("/quizzes/generate")
@login_required
@rate_limit("ai_quiz", 10, 600)
def generate_quiz():
    data = json_body()
    uid = g.current_user.id
    topic = owned_or_404(Topic, str(data["topic_id"])) if data.get("topic_id") else None
    doc = owned_or_404(Document, str(data["document_id"])) if data.get("document_id") else None
    if topic is None and doc is None:
        return _err("Please choose a topic or a document for the quiz.")
    if doc is not None and doc.status != "ready":
        return _err("That document is not ready yet.")

    length = clamp_int(data.get("num_questions"), 3, 10, 5)
    difficulty = normalize_level(str(data.get("difficulty", "medium")))
    feedback_mode = "end" if data.get("feedback_mode") == "end" else "immediate"
    objective = str(data.get("objective", "")).strip()[:300] or None
    subject = topic.title if topic else os.path.splitext(doc.filename)[0]

    sources, source_meta = None, []
    if doc is not None:
        chunks = (DocumentChunk.query.filter_by(user_id=uid, document_id=doc.id)
                  .order_by(DocumentChunk.chunk_index).all())
        if objective and chunks:
            qvec = get_llm().embed([objective], "RETRIEVAL_QUERY")[0]
            chosen = [chunks[i] for i, _ in rank_chunks(qvec, [c.embedding for c in chunks], 6)]
        else:
            chosen = spread_sample(chunks, 8)
        sources = [{"n": i, "doc_name": doc.filename, "page": c.page_number, "text": c.text}
                   for i, c in enumerate(chosen, 1)]
        source_meta = [{"document_id": doc.id, "filename": doc.filename, "page": c.page_number} for c in chosen]

    per_level = max(2, math.ceil(length * 0.6))
    questions = generate_questions(subject, {lvl: per_level for lvl in LEVELS}, objective, sources)

    quiz = Quiz(user_id=uid, topic_id=topic.id if topic else None, document_id=doc.id if doc else None,
                title=f"{subject} quiz"[:200], objective=objective, difficulty=difficulty,
                length=length, feedback_mode=feedback_mode)
    db.session.add(quiz)
    db.session.flush()
    for i, q in enumerate(questions):
        src = source_meta[q["source_index"] - 1] if q["source_index"] else None
        db.session.add(QuizQuestion(quiz_id=quiz.id, position=i, question=q["question"], choices=q["options"],
                                    answer=q["answer"], explanation=q["explanation"],
                                    difficulty=q["difficulty"], concept=q["concept"], source=src))
    db.session.commit()
    return jsonify(quiz={**quiz.to_dict(), "pool_size": len(questions)}), 201


@bp.get("/quizzes")
@login_required
def list_quizzes():
    quizzes = Quiz.query.filter_by(user_id=g.current_user.id).order_by(Quiz.created_at.desc()).limit(30).all()
    out = []
    for qz in quizzes:
        latest = (QuizAttempt.query.filter_by(quiz_id=qz.id, user_id=g.current_user.id)
                  .order_by(QuizAttempt.started_at.desc()).first())
        out.append({**qz.to_dict(), "latest_attempt": None if latest is None else
                    {"id": latest.id, "status": latest.status, "score": latest.score}})
    return jsonify(quizzes=out)


@bp.get("/quizzes/<quiz_id>")
@login_required
def get_quiz(quiz_id):
    # No questions here on purpose: they are served one at a time by the attempt.
    return jsonify(quiz=owned_or_404(Quiz, quiz_id).to_dict())


# ------------------------------------------------------------------ attempt flow

def _pool(quiz_id):
    return QuizQuestion.query.filter_by(quiz_id=quiz_id).order_by(QuizQuestion.position).all()


def _pool_items(pool):
    return [{"id": q.id, "difficulty": q.difficulty, "position": q.position} for q in pool]


def _history(attempt_id):
    rows = (QuizResponse.query.filter_by(attempt_id=attempt_id)
            .order_by(QuizResponse.created_at.asc(), QuizResponse.id.asc()).all())
    return rows, [{"correct": r.correct, "difficulty": r.difficulty} for r in rows]


@bp.post("/quizzes/<quiz_id>/start")
@login_required
def start_quiz(quiz_id):
    quiz = owned_or_404(Quiz, quiz_id)
    uid = g.current_user.id
    pool = _pool(quiz.id)
    if not pool:
        return _err("This quiz has no questions.")
    total = min(quiz.length, len(pool))

    attempt = (QuizAttempt.query.filter_by(quiz_id=quiz.id, user_id=uid, status="active")
               .order_by(QuizAttempt.started_at.desc()).first())
    if attempt is None:  # resume an unfinished attempt instead of creating duplicates
        first = pick_next_question(_pool_items(pool), [], quiz.difficulty)
        attempt = QuizAttempt(quiz_id=quiz.id, user_id=uid, current_difficulty=quiz.difficulty,
                              current_question_id=first["id"], total=total)
        db.session.add(attempt)
        db.session.commit()

    answered = QuizResponse.query.filter_by(attempt_id=attempt.id).count()
    current = db.session.get(QuizQuestion, attempt.current_question_id) if attempt.current_question_id else None
    if current is None:  # the attempt had already run out of questions
        _finalize(attempt, quiz)
        return jsonify(error="That attempt is already finished.", attempt_id=attempt.id), 409
    return jsonify(attempt_id=attempt.id, total=attempt.total, answered=answered,
                   difficulty=attempt.current_difficulty, feedback_mode=quiz.feedback_mode,
                   question=_public_question(current, answered + 1, attempt.total)), 201


@bp.post("/quiz-attempts/<attempt_id>/answer")
@login_required
def answer_question(attempt_id):
    attempt = owned_or_404(QuizAttempt, attempt_id)
    if attempt.status != "active":
        return _err("This quiz attempt is already finished.", 409)
    data = json_body()
    question_id = str(data.get("question_id", ""))
    if question_id != attempt.current_question_id:  # blocks duplicate or out-of-order submissions
        return _err("That is not the current question.", 409)

    quiz = db.session.get(Quiz, attempt.quiz_id)
    question = db.session.get(QuizQuestion, question_id)
    submitted = str(data.get("answer", "")).strip()
    if not submitted:
        return _err("Please choose an answer.")
    correct = submitted == question.answer
    response = QuizResponse(
        attempt_id=attempt.id, question_id=question.id, user_id=g.current_user.id, submitted_answer=submitted,
        correct=correct, difficulty=question.difficulty, concept=question.concept,
        response_time_ms=clamp_int(data.get("response_time_ms"), 0, 3_600_000, None)
        if data.get("response_time_ms") is not None else None,
    )
    db.session.add(response)
    try:
        db.session.flush()
    except IntegrityError:  # two identical submissions at the same moment
        db.session.rollback()
        return _err("That question was already answered.", 409)

    _, history = _history(attempt.id)
    answered = len(history)
    before = attempt.current_difficulty
    after = next_difficulty(before, history)

    asked = [r.question_id for r in QuizResponse.query.filter_by(attempt_id=attempt.id).all()]
    next_q = None
    finished = answered >= attempt.total
    if not finished:
        picked = pick_next_question(_pool_items(_pool(quiz.id)), asked, after)
        if picked is None:
            finished = True
        else:
            next_q = db.session.get(QuizQuestion, picked["id"])
            attempt.current_difficulty = after
            attempt.current_question_id = next_q.id
    if finished:
        attempt.current_question_id = None
    db.session.commit()

    if finished:
        _finalize(attempt, quiz)

    body = {"recorded": True, "finished": finished, "answered": answered, "total": attempt.total,
            "next_question": None if next_q is None else _public_question(next_q, answered + 1, attempt.total)}
    if quiz.feedback_mode == "immediate":
        body.update({
            "correct": correct, "correct_answer": question.answer, "explanation": question.explanation,
            "source": question.source, "difficulty_before": before, "difficulty_after": after,
            "difficulty_changed": before != after,
        })
    return jsonify(body)


def _finalize(attempt, quiz):
    """Close the attempt once: save the score and turn it into mastery evidence."""
    if attempt.status == "completed":
        return
    rows, _ = _history(attempt.id)
    if not rows:
        return
    correct = sum(1 for r in rows if r.correct)
    weight_total = sum(DIFFICULTY_WEIGHT[r.difficulty] for r in rows)
    weight_correct = sum(DIFFICULTY_WEIGHT[r.difficulty] for r in rows if r.correct)
    attempt.status = "completed"
    attempt.completed_at = utc_now()
    attempt.score = round(correct / len(rows) * 100, 1)
    record_mastery_event(g.current_user.id, quiz.topic_id, "quiz", weight_correct / weight_total, len(rows), attempt.id)
    db.session.add(LearningActivity(user_id=g.current_user.id, topic_id=quiz.topic_id, activity_type="quiz"))
    db.session.commit()


@bp.post("/quiz-attempts/<attempt_id>/complete")
@login_required
def complete_attempt(attempt_id):
    attempt = owned_or_404(QuizAttempt, attempt_id)
    if attempt.status == "active":
        quiz = db.session.get(Quiz, attempt.quiz_id)
        attempt.current_question_id = None
        db.session.commit()
        _finalize(attempt, quiz)
    return jsonify(_results(attempt))


@bp.get("/quiz-attempts/<attempt_id>/results")
@login_required
def attempt_results(attempt_id):
    return jsonify(_results(owned_or_404(QuizAttempt, attempt_id)))


def _results(attempt):
    quiz = db.session.get(Quiz, attempt.quiz_id)
    rows, _ = _history(attempt.id)
    questions = {q.id: q for q in _pool(quiz.id)}
    total = len(rows)
    correct = sum(1 for r in rows if r.correct)

    by_difficulty = OrderedDict((lvl, {"correct": 0, "total": 0}) for lvl in LEVELS)
    by_concept = OrderedDict()
    missed = []
    for r in rows:
        by_difficulty[r.difficulty]["total"] += 1
        by_difficulty[r.difficulty]["correct"] += int(r.correct)
        c = by_concept.setdefault(r.concept, {"concept": r.concept, "correct": 0, "total": 0})
        c["total"] += 1
        c["correct"] += int(r.correct)
        if not r.correct:
            q = questions[r.question_id]
            missed.append({"question": q.question, "your_answer": r.submitted_answer, "correct_answer": q.answer,
                           "explanation": q.explanation, "source": q.source, "difficulty": q.difficulty})
    concepts = []
    for c in by_concept.values():
        acc = c["correct"] / c["total"]
        concepts.append({**c, "accuracy": round(acc, 2), "status": "mastered" if acc >= CONCEPT_OK else "needs_revision"})
    asked_concepts = set(by_concept)
    not_assessed = sorted({q.concept for q in questions.values()} - asked_concepts)
    weak = [c["concept"] for c in concepts if c["status"] == "needs_revision"]

    mastery = None
    next_steps = []
    if quiz.topic_id:
        topic = db.session.get(Topic, quiz.topic_id)
        events = [{"score": e.score, "n_items": e.n_items, "source": e.source, "created_at": _aware(e.created_at),
                   "ref_id": e.ref_id}
                  for e in MasteryEvent.query.filter_by(user_id=attempt.user_id, topic_id=quiz.topic_id).all()]
        now = utc_now()
        after = compute_mastery(events, now)
        prior = compute_mastery([e for e in events if e["ref_id"] != attempt.id], now)
        mastery = {"topic_id": quiz.topic_id, "title": topic.title if topic else None,
                   "before": None if prior is None else prior["mastery"],
                   "after": None if after is None else after["mastery"], "status": classify(after)}
        if mastery["status"] == "needs_revision":
            next_steps.append({"type": "review", "label": "Revise this topic", "url": f"/topic/{quiz.topic_id}"})
    if weak:
        next_steps.insert(0, {"type": "retry_weak", "label": "Practise weak concepts with easier questions",
                              "objective": ", ".join(weak[:3]), "difficulty": "easy",
                              "topic_id": quiz.topic_id, "document_id": quiz.document_id})
    if not weak and total:
        next_steps.append({"type": "harder", "label": "Try a harder quiz", "difficulty": "hard",
                           "topic_id": quiz.topic_id, "document_id": quiz.document_id})

    return {
        "attempt_id": attempt.id, "quiz_id": quiz.id, "title": quiz.title, "status": attempt.status,
        "score": attempt.score, "correct": correct, "total": total,
        "by_difficulty": by_difficulty, "by_concept": concepts, "not_assessed_concepts": not_assessed,
        "missed": missed, "mastery": mastery, "next_steps": next_steps,
        "completed_at": iso(attempt.completed_at),
    }


def _aware(dt):
    from ..models.base import as_utc
    return as_utc(dt)
