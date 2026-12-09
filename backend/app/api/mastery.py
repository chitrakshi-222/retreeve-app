"""Feature B: topic mastery and knowledge gaps."""
from flask import Blueprint, g, jsonify

from ..models.base import iso
from ..models.learning import MasteryEvent
from ..services.learning_data import info_to_json, load_context
from ..services.mastery_service import DEFAULT_CONFIG, classify, find_gaps, is_declining, is_stale
from ..utils.permissions import login_required, owned_or_404
from ..models.learning import Topic

bp = Blueprint("mastery", __name__, url_prefix="/api")


def _topic_row(t, ctx):
    info = ctx["infos"].get(t.id)
    events = ctx["events_by_topic"].get(t.id, [])
    return {
        "topic_id": t.id,
        "title": t.title,
        "status": classify(info),
        "mastery": None if info is None else info["mastery"],
        "confidence": None if info is None else info["confidence"],
        "evidence_count": 0 if info is None else info["evidence_count"],
        "last_assessed_at": None if info is None else iso(info["last_assessed_at"]),
        "recent_scores": [] if info is None else info["recent_scores"],
        "declining": is_declining(events),
        "stale": is_stale(info, ctx["now"]),
    }


def _mastery_payload(user_id):
    ctx = load_context(user_id)
    rows = [_topic_row(t, ctx) for t in ctx["topics"]]
    summary = {"strong": 0, "needs_revision": 0, "not_assessed": 0}
    for r in rows:
        summary[r["status"]] += 1
    return {"topics": rows, "summary": summary, "low_threshold": DEFAULT_CONFIG["low_threshold"]}


@bp.get("/mastery")
@login_required
def mastery():
    return jsonify(_mastery_payload(g.current_user.id))


@bp.post("/mastery/recalculate")
@login_required
def recalculate():
    # Mastery is calculated fresh from the evidence every time, so this simply returns the latest numbers.
    return jsonify(_mastery_payload(g.current_user.id))


@bp.get("/mastery/topics/<topic_id>")
@login_required
def mastery_topic(topic_id):
    topic = owned_or_404(Topic, topic_id)
    ctx = load_context(g.current_user.id)
    row = _topic_row(topic, ctx)
    events = (MasteryEvent.query.filter_by(user_id=g.current_user.id, topic_id=topic.id)
              .order_by(MasteryEvent.created_at.desc()).limit(10).all())
    row["details"] = info_to_json(ctx["infos"].get(topic.id))
    row["evidence"] = [{"source": e.source, "score": round(e.score, 3), "n_items": e.n_items,
                        "created_at": iso(e.created_at)} for e in events]
    return jsonify(row)


@bp.get("/knowledge-gaps")
@login_required
def knowledge_gaps():
    ctx = load_context(g.current_user.id)
    topics = [{"id": t.id, "title": t.title} for t in ctx["topics"]]
    titles = {t["id"]: t["title"] for t in topics}
    gaps, not_assessed = find_gaps(topics, ctx["edges"], ctx["infos"], ctx["events_by_topic"], ctx["now"])
    out = []
    for g_ in gaps:
        action_type = "review" if g_["type"] == "stale" else "quiz"
        out.append({
            **g_,
            "title": titles.get(g_["topic_id"], "?"),
            "affects_titles": [titles[a] for a in g_["affects"] if a in titles],
            "action": {
                "type": action_type,
                "label": "Refresh with a quiz" if g_["type"] == "stale" else "Practise with a quiz",
                "url": f"/quiz?topic={g_['topic_id']}",
            },
        })
    return jsonify(gaps=out, not_assessed=[{"topic_id": i, "title": titles[i], "url": f"/quiz?topic={i}"}
                                           for i in not_assessed])
