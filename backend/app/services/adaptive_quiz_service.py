"""Adaptive difficulty policy for quizzes (pure functions, easy to test).

Policy (all numbers can be changed in DEFAULT_POLICY):
- Only answers given at the CURRENT difficulty count (so level does not change every question).
- 2 correct in a row AND recent accuracy >= 70%  -> one level harder (up to Hard)
- 2 wrong in a row, OR (3+ answers and recent accuracy <= 40%) -> one level easier (down to Easy)
- Otherwise keep the same level.
"""

LEVELS = ["easy", "medium", "hard"]

DEFAULT_POLICY = {
    "up_streak": 2,
    "down_streak": 2,
    "up_accuracy": 0.70,
    "down_accuracy": 0.40,
    "window": 4,
    "min_answers_for_accuracy_rule": 3,
}


def normalize_level(level: str, default: str = "medium") -> str:
    level = (level or "").strip().lower()
    return level if level in LEVELS else default


def next_difficulty(current: str, history, policy=None) -> str:
    """history: list of {"correct": bool, "difficulty": str}, oldest first."""
    p = {**DEFAULT_POLICY, **(policy or {})}
    current = normalize_level(current)
    idx = LEVELS.index(current)

    # only answers since the last level change
    recent = []
    for item in reversed(history):
        if item.get("difficulty") != current:
            break
        recent.append(bool(item.get("correct")))
    recent.reverse()
    if not recent:
        return current

    window = recent[-p["window"]:]
    accuracy = sum(window) / len(window)

    def trailing(value: bool) -> int:
        n = 0
        for answer in reversed(recent):
            if answer is value:
                n += 1
            else:
                break
        return n

    if trailing(True) >= p["up_streak"] and accuracy >= p["up_accuracy"]:
        return LEVELS[min(idx + 1, len(LEVELS) - 1)]
    if trailing(False) >= p["down_streak"] or (
        len(recent) >= p["min_answers_for_accuracy_rule"] and accuracy <= p["down_accuracy"]
    ):
        return LEVELS[max(idx - 1, 0)]
    return current


def pick_next_question(pool, asked_ids, target: str):
    """Choose the next unasked question: target level first, then the nearest level.

    pool: list of {"id", "difficulty", "position"}. Returns one pool item or None.
    """
    target = normalize_level(target)
    asked = set(asked_ids)
    remaining = [q for q in pool if q["id"] not in asked]
    if not remaining:
        return None
    t = LEVELS.index(target)
    remaining.sort(key=lambda q: (abs(LEVELS.index(normalize_level(q["difficulty"])) - t), q["position"]))
    return remaining[0]
