// src/appwrite/notification_service.js
// Notifications now come from our Flask backend.
// The old app used a live (realtime) connection; the new one checks every 30 seconds.
import { apiFetch } from "../api/client";

const seenIds = new Set();

// Get notifications of the logged-in user (the server filters by login)
export async function getUserNotifications(userId, onlyUnread = false) {
  const res = await apiFetch("/api/notifications");
  const list = res.notifications || [];
  list.forEach((n) => seenIds.add(n.$id));
  return onlyUnread ? list.filter((n) => !n.isRead) : list;
}

export async function markAsRead(notificationId) {
  return apiFetch(`/api/notifications/${notificationId}/read`, { method: "POST", body: {} });
}

// Keep the same name as before: returns a function that stops the checking.
export function subscribeToNotifications(userId, callback, everyMs = 30000) {
  const timer = setInterval(async () => {
    try {
      const res = await apiFetch("/api/notifications");
      (res.notifications || [])
        .filter((n) => !seenIds.has(n.$id))
        .reverse()
        .forEach((n) => {
          seenIds.add(n.$id);
          callback(n);
        });
    } catch {
      // ignore short network problems; we will try again in 30 seconds
    }
  }, everyMs);
  return () => clearInterval(timer);
}
