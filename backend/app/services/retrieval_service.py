"""Find the document chunks most similar to a question (cosine similarity)."""
import numpy as np


def rank_chunks(query_vec, chunk_vecs, k=6):
    """Return [(index, score), ...] for the k best chunks, best first.

    Vectors are assumed to be L2-normalised, so the dot product equals cosine similarity.
    """
    if not len(chunk_vecs):
        return []
    matrix = np.asarray(chunk_vecs, dtype=np.float32)
    query = np.asarray(query_vec, dtype=np.float32)
    scores = matrix @ query
    k = min(k, len(scores))
    top = np.argpartition(-scores, k - 1)[:k]
    top = top[np.argsort(-scores[top])]
    return [(int(i), float(scores[i])) for i in top]


def spread_sample(items, n):
    """Pick up to n items evenly spread across a list (used for summaries and quizzes)."""
    if len(items) <= n:
        return list(items)
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]
