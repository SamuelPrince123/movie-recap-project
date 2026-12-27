// Shared API helper for Movie Recap Studio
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
    if (res.status === 204) return null;
    return await res.json();
  } catch (e) {
    throw new Error(e.message || "Network error");
  }
}

function uploadClipWithProgress(projectId, file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}/api/projects/${projectId}/upload`, true);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) {
        onProgress(Math.round((e.loaded / e.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try { resolve(JSON.parse(xhr.responseText)); }
        catch (_) { resolve({ raw: xhr.responseText }); }
      } else {
        let msg = `HTTP ${xhr.status}`;
        try { const d = JSON.parse(xhr.responseText); if (d.detail) msg = d.detail; } catch (_) {}
        reject(new Error(msg));
      }
    };
    xhr.onerror = () => reject(new Error("Network error during upload"));
    xhr.ontimeout = () => reject(new Error("Upload timed out"));

    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

window.api = {
  baseUrl: API_BASE,
  health: () => apiRequest("/api/health"),
  listProjects: () => apiRequest("/api/projects"),
  createProject: (movie_title) =>
    apiRequest("/api/projects", { method: "POST", body: JSON.stringify({ movie_title }) }),
  getProject: (id) => apiRequest(`/api/projects/${id}`),
  getProjectFiles: (id) => apiRequest(`/api/projects/${id}/files`),
  uploadClip: uploadClipWithProgress,
  analyzeProject: (id) => apiRequest(`/api/projects/${id}/analyze`, { method: "POST" }),
  getAnalysis: (id) => apiRequest(`/api/projects/${id}/analysis`),
  researchProject: (id) => apiRequest(`/api/projects/${id}/research`, { method: "POST" }),
  getResearch: (id) => apiRequest(`/api/projects/${id}/research`),
  compareProject: (id) => apiRequest(`/api/projects/${id}/compare`, { method: "POST" }),
  getComparison: (id) => apiRequest(`/api/projects/${id}/comparison`),
  buildStoryline: (id) => apiRequest(`/api/projects/${id}/storyline`, { method: "POST" }),
  getStoryline: (id) => apiRequest(`/api/projects/${id}/storyline`),
  generateScript: (id, mode = "full_movie", target_words = null, working_target = null) => apiRequest(`/api/projects/${id}/script?mode=${encodeURIComponent(mode)}${target_words ? "&target_words=" + encodeURIComponent(target_words) : ""}${working_target ? "&working_target=" + encodeURIComponent(working_target) : ""}`, { method: "POST" }),
  getScript: (id) => apiRequest(`/api/projects/${id}/script`),
  updateScript: (id, full_script) =>
    apiRequest(`/api/projects/${id}/script`, {
      method: "PUT",
      body: JSON.stringify({ full_script }),
    }),
  listTTSVoices: () => apiRequest("/api/tts/voices"),
  generateTTS: (id, voice, rate, pitch) =>
    apiRequest(`/api/projects/${id}/tts`, {
      method: "POST",
      body: JSON.stringify({ voice, rate, pitch }),
    }),
  getTTS: (id) => apiRequest(`/api/projects/${id}/tts`),
  ttsAudioUrl: (id) => `${API_BASE}/api/projects/${id}/tts/audio?t=${Date.now()}`,
  triggerVideoExport: (id) => apiRequest(`/api/projects/${id}/video`, { method: "POST" }),
  getVideoStatus: (id) => apiRequest(`/api/projects/${id}/video`),
  finalVideoUrl: (id) => `${API_BASE}/api/projects/${id}/download/final?t=${Date.now()}`,
  settingsSummary: () => apiRequest("/api/settings/summary"),
  getYoutubeMetadata: (id) => apiRequest(`/api/projects/${id}/youtube-metadata`),
  publishManifest: () => apiRequest("/api/manifest/publish", { method: "POST" }),
  storageSummary: () => apiRequest("/api/storage/summary"),
  getWpm: () => apiRequest("/api/settings/script_wpm"),
  setWpm: (wpm) => apiRequest("/api/settings/script_wpm", {
    method: "PUT",
    body: JSON.stringify({ wpm }),
  }),
  getScriptTargetWords: () => apiRequest("/api/settings/script_target_words"),
  setScriptTargetWords: (target_words) => apiRequest("/api/settings/script_target_words", {
    method: "PUT",
    body: JSON.stringify({ target_words }),
  }),
  getScriptWorkingTarget: () => apiRequest("/api/settings/script_working_target"),
  setScriptWorkingTarget: (working_target) => apiRequest("/api/settings/script_working_target", {
    method: "PUT",
    body: JSON.stringify({ working_target }),
  }),
  getBatchDefaultYear: () => apiRequest("/api/settings/batch_default_year"),
  ensureWorker: () => apiRequest("/api/worker/ensure", { method: "POST" }),
  workerStatus: () => apiRequest("/api/worker/status"),
  setBatchDefaultYear: (year) => apiRequest("/api/settings/batch_default_year", {
    method: "PUT",
    body: JSON.stringify({ year }),
  }),
  storageCleanup: (payload) => apiRequest("/api/storage/cleanup", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
};
