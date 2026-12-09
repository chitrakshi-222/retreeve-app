// src/appwrite/notes_service.js  (talks to our Flask backend)
import { apiFetch } from "../api/client";

class NotesService {
  // Return the topic's notes (HTML string) and the topic itself
  async getNotes(topicId) {
    const res = await apiFetch(`/api/topics/${topicId}/notes`);
    return { notes: res.notes || "", topic: res.topic };
  }

  // Save the notes HTML
  async saveNotes(topicId, notesHtml) {
    return await apiFetch(`/api/topics/${topicId}/notes`, {
      method: "PUT",
      body: { notes: notesHtml },
    });
  }
}

const notesService = new NotesService();
export default notesService;
