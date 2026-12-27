// Settings page logic
const banner = document.getElementById("status-banner");
const apiStatus = document.getElementById("api-status");
const usageToday = document.getElementById("usage-today");
const storageTotal = document.getElementById("storage-total");
let storageFoldersShown = 10;  // pagination
const storageDetail = document.getElementById("storage-detail");
const projectsTotal = document.getElementById("projects-total");
const recentJobsBody = document.getElementById("recent-jobs-body");

function humanSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function badge(ok, yesText, noText) {
  return ok
    ? `<span class="conf-badge conf-high">${yesText}</span>`
    : `<span class="conf-badge conf-low">${noText}</span>`;
}

async function loadSummary() {
  try {
    const s = await window.api.settingsSummary();
    banner.textContent = `✅ Backend online — v${s.version}`;
    banner.className = "banner banner-ok";

    // API status
    apiStatus.innerHTML = `
      <div class="mini-card">
        <div><strong>Gemini</strong> ${badge(s.api_status.gemini_configured, "configured", "missing")}</div>
        <div class="muted">Model: ${s.api_status.gemini_model}</div>
      </div>
      <div class="mini-card">
        <div><strong>TMDB</strong> ${badge(s.api_status.tmdb_configured, "configured", "missing")}</div>
      </div>
      <div class="mini-card">
        <div><strong>OMDb</strong> ${badge(s.api_status.omdb_configured, "configured", "missing")}</div>
      </div>
      <div class="mini-card">
        <div><strong>Edge TTS</strong> ${badge(s.api_status.edge_tts_available, "available", "missing")}</div>
      </div>
    `;

    // Usage today
    const u = s.usage_today;
    const pct = u.gemini_limit > 0 ? (u.gemini_calls / u.gemini_limit) * 100 : 0;
    const warnClass =
      pct >= 100 ? "conf-low" : pct >= 80 ? "conf-medium" : "conf-high";
    usageToday.innerHTML = `
      <div><strong>Date (UTC):</strong> ${u.date}</div>
      <div><strong>Gemini API calls:</strong> ${u.gemini_calls} / ${u.gemini_limit}
        <span class="conf-badge ${warnClass}">${pct.toFixed(0)}% used</span>
      </div>
      <div class="muted">Remaining today: ${u.gemini_remaining} calls</div>
      <div class="muted">Edge TTS: no daily limit, no key required</div>
    `;

    // Storage
    storageTotal.textContent = `Total: ${humanSize(s.storage.total_bytes)} across ${s.storage.project_folders.length} project folder(s)`;
    storageDetail.innerHTML = "";
    s.storage.project_folders.slice().reverse().slice(0, storageFoldersShown).forEach((f) => {
      const div = document.createElement("div");
      div.className = "mini-card";
      div.innerHTML = `
        <div><strong>${f.project_folder}</strong> — ${humanSize(f.size_bytes)}</div>
        <div class="muted">${f.files.join(", ") || "(empty)"}</div>
      `;
      storageDetail.appendChild(div);
    });
    if (s.storage.project_folders.length > storageFoldersShown) {
      const moreDiv = document.createElement("div");
      moreDiv.style.textAlign = "center";
      moreDiv.style.marginTop = ".75rem";
      const moreCount = Math.min(10, s.storage.project_folders.length - storageFoldersShown);
      const btn = document.createElement("button");
      btn.className = "btn-small";
      btn.textContent = `Show ${moreCount} more (${s.storage.project_folders.length - storageFoldersShown} left)`;
      btn.addEventListener("click", () => {
        storageFoldersShown += 10;
        loadSummary();
      });
      moreDiv.appendChild(btn);
      storageDetail.appendChild(moreDiv);
    }

    // Projects total
    projectsTotal.textContent = `${s.projects.total} project(s) in the database.`;

    // Recent jobs
    recentJobsBody.innerHTML = "";
    (s.recent_jobs || []).forEach((j) => {
      const tr = document.createElement("tr");
      const statusClass =
        j.status === "completed" ? "conf-high"
        : j.status === "failed" ? "conf-low"
        : "conf-medium";
      const finished = j.completed_at
        ? new Date(j.completed_at).toLocaleString()
        : "—";
      tr.innerHTML = `
        <td>#${j.job_id}</td>
        <td>#${j.project_id}</td>
        <td>${j.step}</td>
        <td><span class="conf-badge ${statusClass}">${j.status}</span></td>
        <td class="muted">${finished}</td>
      `;
      recentJobsBody.appendChild(tr);
    });
    if (!s.recent_jobs || s.recent_jobs.length === 0) {
      recentJobsBody.innerHTML = '<tr><td colspan="5" class="muted">No jobs yet.</td></tr>';
    }
  } catch (e) {
    banner.textContent = `⚠️ ${e.message}`;
    banner.className = "banner banner-error";
  }
}

loadSummary();
