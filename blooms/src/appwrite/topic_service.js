// src/appwrite/topic_service.js
// Same file name and method names as before, so no page needs changing.
// It now talks to our own Flask backend instead of Appwrite.
import { apiFetch } from "../api/client";

class TopicService {
  // Create a new topic (the server knows the user from the login cookie)
  async createTopic({
    title,
    notes = "",
    status = "learning",
    lastReviewedAt = null,
    nextReviewAt = null,
  }) {
    try {
      return await apiFetch("/api/topics", {
        method: "POST",
        body: { title, notes, status, lastReviewedAt, nextReviewAt },
      });
    } catch (error) {
      console.error("TopicService :: createTopic :: error", error);
      return false;
    }
  }

  // Get all topics of the logged-in user -> { documents: [...], total }
  async getUserTopics() {
    try {
      return await apiFetch("/api/topics");
    } catch (error) {
      console.error("TopicService :: getUserTopics :: error", error);
      return { documents: [] };
    }
  }

  async searchTopics(userId, searchText) {
    try {
      const res = await apiFetch(`/api/topics?q=${encodeURIComponent(searchText)}`);
      return res.documents || [];
    } catch (error) {
      console.error("TopicService :: searchTopics :: error", error);
      return [];
    }
  }

  async getTopicsByStatus(userId, status) {
    try {
      const res = await apiFetch(`/api/topics?status=${encodeURIComponent(status)}`);
      return res.documents || [];
    } catch (error) {
      console.error("TopicService :: getTopicsByStatus :: error", error);
      return [];
    }
  }

  async getTopic(id) {
    try {
      return await apiFetch(`/api/topics/${id}`);
    } catch (error) {
      console.error("TopicService :: getTopic :: error", error);
      return null;
    }
  }

  async updateTopic(id, data) {
    try {
      return await apiFetch(`/api/topics/${id}`, { method: "PATCH", body: data });
    } catch (error) {
      console.error("TopicService :: updateTopic :: error", error);
      return false;
    }
  }

  async deleteTopic(id) {
    try {
      await apiFetch(`/api/topics/${id}`, { method: "DELETE" });
      return true;
    } catch (error) {
      console.error("TopicService :: deleteTopic :: error", error);
      return false;
    }
  }

  async updateTopicStatus(id, newStatus) {
    try {
      return await apiFetch(`/api/topics/${id}`, { method: "PATCH", body: { status: newStatus } });
    } catch (error) {
      console.error("TopicService :: updateTopicStatus :: error", error);
      throw error;
    }
  }

  async getTestResults(topicId) {
    const topic = await this.getTopic(topicId);
    return topic?.test_results || [];
  }

  async updateTopicNotes(id, newNotes) {
    try {
      return await apiFetch(`/api/topics/${id}`, { method: "PATCH", body: { notes: newNotes } });
    } catch (error) {
      console.error("TopicService :: updateTopicNotes :: error", error);
      return false;
    }
  }

  // The server now saves the score, weak areas and next review date when a test is
  // submitted (so the score cannot be faked from the browser). This stays for compatibility.
  async appendTestResult(topicId) {
    return this.getTopic(topicId);
  }
}

const topicService = new TopicService();
export default topicService;
