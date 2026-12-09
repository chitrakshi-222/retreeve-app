// src/appwrite/space_service.js
// Small helpers for review dates and statuses. Data comes from our Flask backend.
import { apiFetch } from "../api/client";

export class SpacedRepetitionService {
  getNextReviewDate(lastReviewed, interval) {
    const date = new Date(lastReviewed);
    date.setDate(date.getDate() + interval);
    return date;
  }

  getStatus(lastReviewed, nextReview) {
    const now = new Date();
    if (nextReview <= now) return "due";
    const diff = (nextReview - now) / (1000 * 60 * 60 * 24);
    if (diff <= 1) return "learning";
    if (diff <= 7) return "reviewing";
    return "mastered";
  }

  async getUserTopics() {
    try {
      const res = await apiFetch("/api/topics");
      const mapped = res.documents.map((doc) => {
        const lastReviewed = doc.last_reviewed_at ? new Date(doc.last_reviewed_at) : new Date();
        const nextReview = this.getNextReviewDate(lastReviewed, doc.interval || 1);
        return {
          ...doc,
          lastReviewed: lastReviewed.toLocaleDateString(),
          nextReviewDate: nextReview.toLocaleDateString(),
          status: this.getStatus(lastReviewed, nextReview),
        };
      });
      mapped.sort((a, b) => new Date(a.nextReviewDate) - new Date(b.nextReviewDate));
      return mapped;
    } catch (error) {
      console.error("Error fetching user topics:", error);
      return [];
    }
  }

  async getDueTopics() {
    try {
      const res = await apiFetch("/api/topics");
      const now = new Date();
      return res.documents.filter((t) => t.next_review_date && new Date(t.next_review_date) <= now);
    } catch (error) {
      console.error("Error fetching due topics:", error);
      return [];
    }
  }

  async markAsMastered(topicId) {
    return apiFetch(`/api/topics/${topicId}`, { method: "PATCH", body: { status: "mastered" } });
  }

  async unmarkAsMastered(topicId) {
    return apiFetch(`/api/topics/${topicId}`, { method: "PATCH", body: { status: "learning" } });
  }

  async markAsImportant(topicId) {
    return apiFetch(`/api/topics/${topicId}`, { method: "PATCH", body: { important: true } });
  }

  async unmarkAsImportant(topicId) {
    return apiFetch(`/api/topics/${topicId}`, { method: "PATCH", body: { important: false } });
  }
}

const spacedService = new SpacedRepetitionService();
export default spacedService;
