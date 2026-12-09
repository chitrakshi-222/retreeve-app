// src/api/client.js
// One small helper used by all services to talk to our Flask backend.
// In development, Vite forwards "/api/..." to Flask (see vite.config.js).
// On Render, the static site forwards "/api/*" to the backend service (see DEPLOY guide),
// so the base URL stays empty (same address as the website) and login cookies just work.
const BASE = import.meta.env.VITE_API_BASE_URL || "";

async function request(path, { method = "GET", body, formData } = {}) {
  const headers = {};
  let payload;
  if (formData) {
    payload = formData; // the browser sets the multipart header itself
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      credentials: "include", // send the login cookie
      headers,
      body: payload,
    });
  } catch {
    throw new Error("Cannot reach the server. Please check your connection and try again.");
  }

  let data = null;
  try {
    data = await res.json();
  } catch {
    // response had no JSON body
  }

  if (!res.ok) {
    const err = new Error(data?.error || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const apiFetch = request;
export const fileUrl = (path) => `${BASE}${path}`;
