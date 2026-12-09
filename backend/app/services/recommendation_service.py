"""Explainable 'what should I study next?' scoring (pure functions).

    priority = 0.35 * knowledge_gap  + 0.25 * prerequisite_readiness + 0.20 * goal_relevance
             + 0.10 * recency        + 0.10 * learner_preference

Every component is 0..1. This is a transparent rule-based recommender, NOT a trained ML model
(there is not enough interaction data yet to train one honestly).
Note: the app has no 'learning goals' screen yet, so goal_relevance uses the star ("important") flag.
"""
from datetime import timedelta

from .mastery_service import (
    STATUS_NEEDS_REVISION,
    STATUS_NOT_ASSESSED,
    classify,
    is_declining,
    is_stale,
    prerequisites_of,
)

WEIGHTS = {
    "knowledge_gap": 0.35,
    "prerequisite_readiness": 0.25,
    "goal_relevance": 0.20,
    "recency": 0.10,
    "learner_preference": 0.10,
}
UNASSESSED_GAP = 0.6          # unknown knowledge: worth checking, but less urgent than a proven weak topic
NOT_RELEVANT_HIDE_DAYS = 14   # a topic marked "not relevant" is hidden for this long


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def preference_score(feedback_actions):
    """feedback_actions: list of strings (newest last) for ONE topic."""
    score = 0.5
    for action in feedback_actions[-6:]:
        score += {"start": 0.1, "saved": 0.1, "completed": 0.05, "not_relevant": -0.3}.get(action, 0)
    return _clamp(score)


def difficulty_label(info):
    if info is None:
        return "Medium"
    m = info["mastery"]
    return "Easy" if m < 0.4 else "Medium" if m < 0.7 else "Hard"


def score_topics(topics, edges, infos, events_by_topic, feedback, now, top_k=5, config=None):
    """topics: list of dicts {id,title,status,important,next_review_date}.

    feedback: topic_id -> list of {"action", "created_at"} (oldest first).
    Returns the top_k recommendations, each with score, reason, components and an action.
    """
    results = []
    titles = {t["id"]: t["title"] for t in topics}

    for t in topics:
        tid = t["id"]
        info = infos.get(tid)
        status = classify(info, config)
        fb = feedback.get(tid, [])

        # hide topics the learner recently rejected
        rejected = [f for f in fb if f["action"] == "not_relevant"
                    and now - f["created_at"] < timedelta(days=NOT_RELEVANT_HIDE_DAYS)]
        if rejected:
            continue

        next_review = t.get("next_review_date")
        days_until_due = (next_review - now).total_seconds() / 86400 if next_review else 7
        is_due = days_until_due <= 0
        declining = is_declining(events_by_topic.get(tid, []), config)
        stale = is_stale(info, now, config)

        # skip finished topics unless a revision is actually recommended
        if t.get("status") == "mastered" and not (is_due or declining or stale or status == STATUS_NEEDS_REVISION):
            continue

        gap = UNASSESSED_GAP if info is None else 1 - info["mastery"]
        prereqs = prerequisites_of(edges, tid)
        if prereqs:
            vals = [(infos[p]["mastery"] if infos.get(p) else 0.5) for p in prereqs]
            readiness = sum(vals) / len(vals)
        else:
            readiness = 1.0
        relevance = 1.0 if t.get("important") else 0.5
        recency = _clamp(1 - days_until_due / 7)
        preference = preference_score([f["action"] for f in fb])

        comps = {
            "knowledge_gap": round(_clamp(gap), 3),
            "prerequisite_readiness": round(_clamp(readiness), 3),
            "goal_relevance": relevance,
            "recency": round(recency, 3),
            "learner_preference": round(preference, 3),
        }
        priority = sum(WEIGHTS[k] * v for k, v in comps.items())

        # --- human-readable reasons ---
        reasons = []
        if status == STATUS_NOT_ASSESSED:
            reasons.append("Not assessed yet. A short quiz will show where you stand.")
        elif status == STATUS_NEEDS_REVISION:
            reasons.append(f"Mastery is {round(info['mastery'] * 100)}%, below the 60% target.")
        if declining:
            reasons.append("Your recent results are dropping.")
        if stale:
            reasons.append("It has been a while since you were assessed here.")
        if is_due:
            overdue = int(-days_until_due)
            reasons.append("Review is due today." if overdue < 1 else f"Review is overdue by {overdue} day(s).")
        weak_prereqs = [p for p in prereqs if infos.get(p) and classify(infos[p], config) == STATUS_NEEDS_REVISION]
        if weak_prereqs:
            reasons.append(f"Prerequisite '{titles.get(weak_prereqs[0], '?')}' is weak. Consider revising it first.")
        if t.get("important"):
            reasons.append("You starred this topic as important.")
        if not reasons:
            reasons.append("Good time to practise and keep your knowledge fresh.")

        if is_due and status != STATUS_NEEDS_REVISION and info is not None:
            action = {"type": "review", "label": "Review topic", "url": f"/topic/{tid}"}
        else:
            action = {"type": "quiz", "label": "Take a quiz", "url": f"/quiz?topic={tid}"}

        results.append({
            "topic_id": tid,
            "title": t["title"],
            "score": round(priority, 4),
            "reason": " ".join(reasons[:3]),
            "components": comps,
            "difficulty": difficulty_label(info),
            "estimated_minutes": 10 if status == "strong" else 15,
            "action": action,
            "mastery": None if info is None else info["mastery"],
        })

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:top_k]
