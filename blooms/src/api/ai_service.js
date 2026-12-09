// src/api/ai_service.js
// All calls for the new AI features: recommendations, knowledge gaps, documents, tutor and quizzes.
import { apiFetch, fileUrl } from "./client";

const post = (path, body = {}) => apiFetch(path, { method: "POST", body });

const aiService = {
  // ---- recommendations + knowledge
  getRecommendations: (limit = 5) => apiFetch(`/api/recommendations?limit=${limit}`),
  sendRecommendationFeedback: (id, action) => post(`/api/recommendations/${id}/feedback`, { action }),
  getMastery: () => apiFetch("/api/mastery"),
  getKnowledgeGaps: () => apiFetch("/api/knowledge-gaps"),
  getPrerequisites: (topicId) => apiFetch(`/api/topics/${topicId}/prerequisites`),
  addPrerequisite: (topicId, prerequisiteId) =>
    post(`/api/topics/${topicId}/prerequisites`, { prerequisite_id: prerequisiteId }),
  removePrerequisite: (topicId, prerequisiteId) =>
    apiFetch(`/api/topics/${topicId}/prerequisites/${prerequisiteId}`, { method: "DELETE" }),

  // ---- documents
  listDocuments: () => apiFetch("/api/documents"),
  uploadDocument: (file) => {
    const formData = new FormData();
    formData.append("file", file);
    return apiFetch("/api/documents/upload", { method: "POST", formData });
  },
  deleteDocument: (id) => apiFetch(`/api/documents/${id}`, { method: "DELETE" }),
  reprocessDocument: (id) => post(`/api/documents/${id}/process`),
  documentFileUrl: (id, page) => fileUrl(`/api/documents/${id}/file`) + (page ? `#page=${page}` : ""),

  // ---- tutor
  chat: (payload) => post("/api/tutor/chat", payload),
  listConversations: () => apiFetch("/api/tutor/conversations"),
  getConversation: (id) => apiFetch(`/api/tutor/conversations/${id}`),
  deleteConversation: (id) => apiFetch(`/api/tutor/conversations/${id}`, { method: "DELETE" }),

  // ---- quizzes
  generateQuiz: (payload) => post("/api/quizzes/generate", payload),
  startQuiz: (quizId) => post(`/api/quizzes/${quizId}/start`),
  answerQuestion: (attemptId, payload) => post(`/api/quiz-attempts/${attemptId}/answer`, payload),
  completeAttempt: (attemptId) => post(`/api/quiz-attempts/${attemptId}/complete`),
  getResults: (attemptId) => apiFetch(`/api/quiz-attempts/${attemptId}/results`),
};

export default aiService;
