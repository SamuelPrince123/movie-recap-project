// Shared API helper for Movie Recap Studio
// Backend URL — change this later when you deploy the backend online.
const API_BASE = "http://127.0.0.1:8000";

async function apiRequest(path, options = {}) {
  const url = API_BASE + path;
  try {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        if (err.detail) detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
      } catch (_) {}
      throw new Error(detail);
    }
    return await res.json();
  } catch (e) {
    // Network errors (backend offline, DNS, CORS) land here
    throw new Error(e.message || "Network error");
  }
}

window.api = {
  baseUrl: API_BASE,
  health: () => apiRequest("/api/health"),
  listProjects: () => apiRequest("/api/projects"),
  createProject: (movie_title) =>
    apiRequest("/api/projects", {
      method: "POST",
      body: JSON.stringify({ movie_title }),
    }),
  getProject: (id) => apiRequest(`/api/projects/${id}`),
};
