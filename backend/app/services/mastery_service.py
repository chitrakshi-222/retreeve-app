"""Topic mastery and knowledge-gap detection (pure functions, no database).

Mastery model (a simple, explainable heuristic, NOT deep knowledge tracing):

    weighted_accuracy   = average of event scores, where recent and more reliable evidence counts more
    evidence_confidence = 1 - exp(-items / 3)      (more questions answered -> more trust)
    mastery             = weighted_accuracy * evidence_confidence      (0 to 1)

An "event" is one quiz or test result: {"score": 0..1, "n_items": int, "source": "quiz"|"test"|"activity",
"created_at": datetime}. A topic with no events is "not assessed" (never treated as zero).
"""
import math
from datetime import timedelta

DEFAULT_CONFIG = {
    "low_threshold": 0.60,         # below this mastery -> needs revision
    "half_life_days": 14,          # evidence loses half its weight every 14 days
    "confidence_scale": 3.0,       # items / scale in the confidence formula
    "stale_days": 21,              # strong topic not assessed for this long -> stale
    "declining_drop": 0.15,        # recent average this much lower than earlier -> declining
    "source_weight": {"quiz": 1.0, "test": 0.8, "activity": 0.3},
}

STATUS_NOT_ASSESSED = "not_assessed"
STATUS_NEEDS_REVISION = "needs_revision"
STATUS_STRONG = "strong"


def _cfg(config):
    merged = dict(DEFAULT_CONFIG)
    merged.update(config or {})
    return merged


def compute_mastery(events, now, config=None):
    """Return mastery details for one topic, or None if there is no evidence."""
    cfg = _cfg(config)
    events = [e for e in events if e.get("n_items", 0) > 0]
    if not events:
        return None

    total_w = 0.0
    total = 0.0
    items = 0
    for e in events:
        age_days = max((now - e["created_at"]).total_seconds() / 86400, 0)
        recency = 0.5 ** (age_days / cfg["half_life_days"])
        w = cfg["source_weight"].get(e.get("source", "quiz"), 1.0) * recency * min(e["n_items"], 10)
        total_w += w
        total += w * e["score"]
        items += e["n_items"]

    weighted_accuracy = total / total_w if total_w else 0.0
    confidence = 1 - math.exp(-items / cfg["confidence_scale"])
    ordered = sorted(events, key=lambda e: e["created_at"])
    return {
        "mastery": round(weighted_accuracy * confidence, 4),
        "weighted_accuracy": round(weighted_accuracy, 4),
        "confidence": round(confidence, 4),
        "evidence_count": items,
        "event_count": len(events),
        "last_assessed_at": ordered[-1]["created_at"],
        "recent_scores": [round(e["score"], 3) for e in ordered[-5:]],
    }


def classify(info, config=None):
    cfg = _cfg(config)
    if info is None:
        return STATUS_NOT_ASSESSED
    return STATUS_NEEDS_REVISION if info["mastery"] < cfg["low_threshold"] else STATUS_STRONG


def is_declining(events, config=None):
    """Recent results clearly worse than earlier ones (needs at least 3 events)."""
    cfg = _cfg(config)
    ordered = sorted(events, key=lambda e: e["created_at"])
    if len(ordered) < 3:
        return False
    recent = ordered[-2:]
    earlier = ordered[:-2]
    recent_avg = sum(e["score"] for e in recent) / len(recent)
    earlier_avg = sum(e["score"] for e in earlier) / len(earlier)
    return earlier_avg - recent_avg >= cfg["declining_drop"]


def is_stale(info, now, config=None):
    cfg = _cfg(config)
    if info is None or classify(info, cfg) != STATUS_STRONG:
        return False
    return now - info["last_assessed_at"] >= timedelta(days=cfg["stale_days"])


# ---------- topic prerequisite graph ----------

def prerequisites_of(edges, topic_id):
    """edges: list of (topic_id, prerequisite_id). Direct prerequisites of a topic."""
    return [p for t, p in edges if t == topic_id]


def downstream_of(edges, topic_id):
    """Topics that directly require `topic_id`."""
    return [t for t, p in edges if p == topic_id]


def would_create_cycle(edges, topic_id, prerequisite_id):
    """Adding 'topic requires prerequisite' makes a loop if the prerequisite already (indirectly) needs the topic."""
    if topic_id == prerequisite_id:
        return True
    seen = set()
    stack = [prerequisite_id]
    while stack:
        node = stack.pop()
        if node == topic_id:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(prerequisites_of(edges, node))
    return False


# ---------- gap detection ----------

def _pct(x):
    return f"{round(x * 100)}%"


def find_gaps(topics, edges, infos, events_by_topic, now, config=None):
    """Detect knowledge gaps.

    topics: list of {"id","title"}; infos: topic_id -> compute_mastery() result or None.
    Returns (gaps, not_assessed_topic_ids). Every gap carries a plain-language reason.
    """
    cfg = _cfg(config)
    titles = {t["id"]: t["title"] for t in topics}
    thr = cfg["low_threshold"]
    gaps = []
    not_assessed = []

    for t in topics:
        tid = t["id"]
        info = infos.get(tid)
        if info is None:
            not_assessed.append(tid)
            continue
        status = classify(info, cfg)
        affects = downstream_of(edges, tid)

        if status == STATUS_NEEDS_REVISION:
            reason = (
                f"Mastery is {_pct(info['mastery'])}, below the {_pct(thr)} target "
                f"(based on {info['evidence_count']} answered questions)."
            )
            if affects:
                names = ", ".join(titles[a] for a in affects if a in titles)
                reason += f" This may hold back: {names}."
            gaps.append({
                "topic_id": tid, "type": "low_mastery", "severity": round(1 - info["mastery"], 3),
                "reason": reason, "affects": affects,
            })

        if is_declining(events_by_topic.get(tid, []), cfg):
            gaps.append({
                "topic_id": tid, "type": "declining", "severity": 0.5,
                "reason": "Your recent results are lower than your earlier ones. A short revision may help.",
                "affects": affects,
            })

        if is_stale(info, now, cfg):
            days = (now - info["last_assessed_at"]).days
            gaps.append({
                "topic_id": tid, "type": "stale", "severity": 0.3,
                "reason": f"You were strong here, but it was last assessed {days} days ago. Time for a refresher.",
                "affects": affects,
            })

        # prerequisite problems for this (assessed / in-progress) topic
        for pid in prerequisites_of(edges, tid):
            pinfo = infos.get(pid)
            if pinfo is not None and classify(pinfo, cfg) == STATUS_NEEDS_REVISION:
                gaps.append({
                    "topic_id": pid, "type": "prerequisite_gap",
                    "severity": round(1 - pinfo["mastery"] + 0.1, 3),
                    "reason": (
                        f"'{titles.get(pid, 'A prerequisite')}' is weak ({_pct(pinfo['mastery'])}) "
                        f"while you are working on '{titles.get(tid, 'a later topic')}', which depends on it."
                    ),
                    "affects": [tid],
                })
            elif pinfo is None and status == STATUS_NEEDS_REVISION:
                gaps.append({
                    "topic_id": pid, "type": "prerequisite_unassessed", "severity": 0.4,
                    "reason": (
                        f"'{titles.get(tid, 'A topic')}' is weak and its prerequisite "
                        f"'{titles.get(pid, 'a topic')}' has not been assessed yet. Check it first."
                    ),
                    "affects": [tid],
                })

    gaps.sort(key=lambda g: g["severity"], reverse=True)
    return gaps, not_assessed
