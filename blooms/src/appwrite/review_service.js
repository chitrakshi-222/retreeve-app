// src/appwrite/review_service.js
// Tests, weaknesses, points and spaced-repetition updates. Now served by our Flask backend.
// The AI key lives on the server (never in the browser) and answers are only revealed after submit.
import { apiFetch } from "../api/client";

// Remember the question objects we handed to the page, so that after the learner submits
// we can fill in the correct answer on the very same objects (the page highlights q.answer).
const issuedQuestions = new Map();

function remember(result) {
  issuedQuestions.set(result.sessionId, result.questions);
  return result;
}

class ReviewService {
  async generateTest(topicId) {
    if (!topicId) throw new Error("topicId is required");
    const result = await apiFetch(`/api/topics/${topicId}/tests`, { method: "POST", body: {} });
    return remember(result);
  }

  async generateWeaknessTest(weakness, topicId) {
    if (!weakness || !topicId) throw new Error("weakness and topicId are required");
    const result = await apiFetch(`/api/topics/${topicId}/tests`, { method: "POST", body: { weakness } });
    return remember(result);
  }

  async analyzeTest(sessionId, userAnswers) {
    const result = await apiFetch(`/api/tests/${sessionId}/submit`, {
      method: "POST",
      body: { answers: userAnswers },
    });
    // Reveal the answers now that the learner has submitted.
    (issuedQuestions.get(sessionId) || []).forEach((q) => {
      q.answer = result.correctAnswers?.[q.id];
      q.explanation = result.explanations?.[q.id];
    });
    issuedQuestions.delete(sessionId);
    return result;
  }

  async submitTest(sessionId, userAnswers) {
    return this.analyzeTest(sessionId, userAnswers);
  }

  async claimPoints(sessionId) {
    return apiFetch(`/api/tests/${sessionId}/claim`, { method: "POST", body: {} });
  }

  async getUserWeaknesses(userId, topicId = null) {
    const query = topicId ? `?topic_id=${encodeURIComponent(topicId)}` : "";
    const res = await apiFetch(`/api/weaknesses${query}`);
    return res.weaknesses;
  }

  // Used when a topic card is opened or its status is changed (spaced repetition)
  async updateReviewData(topicId, userId, options = {}) {
    return apiFetch(`/api/topics/${topicId}/review`, {
      method: "POST",
      body: { status: options.status || null },
    });
  }
}

const reviewService = new ReviewService();
export default reviewService;
