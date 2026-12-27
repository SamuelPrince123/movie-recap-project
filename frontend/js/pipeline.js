// Pipeline page — live view of pipeline projects

const banner = document.getElementById("status-banner");
const summaryBox = document.getElementById("summary-box");
const projectsBox = document.getElementById("projects-box");

let pipelineShown = 10;  // pagination
let refreshTimer = null;
const STAGE_LABELS = {
  analysis: "🔍 Analysis",
  research: "📚 Research",
  comparison: "⚖️ Comparison",
  storyline: "📖 Storyline",
  script: "✍️ Script",
  tts: "🎙️ TTS",
  video_export: "🎬 Video Export",
  publish: "📤 Publish",
  published: "✅ Published",
};

function humanStage(stage) {
  return STAGE_LABELS[stage] || stage || "—";
}

function badge(text, cls) {
  return `<span class="conf-badge ${cls}">${text}</span>`;
}

function stateBadge(state) {
  const map = {
    running: ["⏳ running", "conf-medium"],
    queued: ["· queued", "conf-medium"],
    waiting_worker: ["⏸ waiting worker", "conf-medium"],
    failed: ["❌ failed", "conf-low"],
    done: ["✅ done", "conf-high"],
    disabled: ["· disabled", "conf-medium"],
  };
  const [t, c] = map[state] || [state, "conf-medium"];
  return badge(t, c);
}

function renderSummary(s) {
  summaryBox.innerHTML = `
    <div style="display:flex;gap:1rem;flex-wrap:wrap;font-size:.9rem;">
      <div><strong>Running:</strong> ${s.running}</div>
      <div><strong>Queued:</strong> ${s.queued}</div>
      <div><strong>Waiting Worker:</strong> ${s.waiting_worker}</div>
      <div><strong>Failed:</strong> ${s.failed}</div>
      <div><strong>Done:</strong> ${s.done}</div>
      <div><strong>Total:</strong> ${s.total}</div>
    </div>`;
}

function renderProjects(projects) {
  if (!projects || projects.length === 0) {
    projectsBox.innerHTML = '<p class="muted">No projects in pipeline yet. Enable one from Batch page or with the API.</p>';
    return;
  }
  projectsBox.innerHTML = "";
  projects.slice().reverse().slice(0, pipelineShown).forEach((p) => {
    const card = document.createElement("div");
    card.className = "mini-card";
    card.style.marginBottom = ".75rem";
    let actions = "";
    if (p.state === "failed") {
      actions = `<button class="btn-small pipeline-continue" data-pid="${p.project_id}">▶ Continue</button>`;
    }
    if (p.state === "running" || p.state === "queued" || p.state === "waiting_worker") {
      actions = `<button class="btn-small pipeline-cancel" data-pid="${p.project_id}">✕ Cancel</button>`;
    }

    const errBox = p.error
      ? `<div style="margin-top:.5rem;padding:.5rem .75rem;background:#7f1d1d;color:#fecaca;border-radius:.3rem;font-size:.85rem;">
           <strong>Error at ${humanStage(p.failed_stage)}:</strong><br>${escapeHtml(p.error)}
         </div>`
      : "";

    // ---- Music details ----
    let musicLine = "";
    if (p.music && p.music.length > 0) {
      const tracks = p.music.map((m) => {
        const t = escapeHtml(m.title || "?");
        const a = escapeHtml(m.artist || "?");
        const lic = escapeHtml(m.license || "");
        const dur = m.duration ? " · " + Math.round(m.duration) + "s" : "";
        return `<strong>${t}</strong> — ${a} <span class="muted">(${lic}${dur})</span>`;
      }).join("<br>");
      musicLine = `<div style="margin-top:.5rem;font-size:.85rem;">
        <span class="muted">🎵 Music:</span><br>${tracks}
      </div>`;
    } else {
      musicLine = `<div style="margin-top:.5rem;font-size:.85rem;" class="muted">🎵 Music: <em>no tracks yet</em></div>`;
    }

    // ---- Script word count ----
    let scriptLine = "";
    if (p.script && p.script.total_words != null) {
      const total = p.script.total_words;
      const target = p.script.target_words;
      const matched = p.script.matched;
      const working = p.script.working_target;
      let info = `✍️ Script: <strong>${total} words</strong>`;
      if (target != null) {
        info += ` <span class="muted">(target: ${target}`;
        if (matched === true) info += ` ✓`;
        else if (matched === false) info += ` ⚠`;
        info += `)`;
      }
      if (working != null && working !== target) {
        info += ` <span class="muted">· used working target: ${working}</span>`;
      }
      scriptLine = `<div style="margin-top:.35rem;font-size:.85rem;">${info}</div>`;
    } else {
      scriptLine = `<div style="margin-top:.35rem;font-size:.85rem;" class="muted">✍️ Script: <em>not generated yet</em></div>`;
    }

    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;gap:.75rem;align-items:center;flex-wrap:wrap;">
        <div style="flex:1;min-width:180px;">
          <div><strong>#${p.project_id} — ${escapeHtml(p.movie_title)}</strong></div>
          <div class="muted" style="font-size:.85rem;">
            Stage: ${humanStage(p.display_stage)} &nbsp;·&nbsp; ${stateBadge(p.state)}
          </div>
        </div>
        <div>${actions}</div>
      </div>
      ${scriptLine}
      ${musicLine}
      ${errBox}
    `;

    const continueBtn = card.querySelector(".pipeline-continue");
    if (continueBtn) {
      continueBtn.addEventListener("click", () => continuePipeline(p.project_id));
    }
    const cancelBtn = card.querySelector(".pipeline-cancel");
    if (cancelBtn) {
      cancelBtn.addEventListener("click", () => cancelPipeline(p.project_id));
    }

    projectsBox.appendChild(card);
  });
  // Show more button if there are more projects
  if (projects.length > pipelineShown) {
    const moreDiv = document.createElement("div");
    moreDiv.style.textAlign = "center";
    moreDiv.style.marginTop = "1rem";
    const moreCount = Math.min(10, projects.length - pipelineShown);
    const btn = document.createElement("button");
    btn.className = "btn-small";
    btn.textContent = `Show ${moreCount} more (${projects.length - pipelineShown} left)`;
    btn.addEventListener("click", () => {
      pipelineShown += 10;
      refresh();
    });
    moreDiv.appendChild(btn);
    projectsBox.appendChild(moreDiv);
  }
}

function escapeHtml(s) {
  return String(s || "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

async function refresh() {
  try {
    const res = await fetch(`${window.api.baseUrl}/api/pipeline/status`, { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    banner.textContent = `✅ Live — updated at ${new Date().toLocaleTimeString()}`;
    banner.className = "banner banner-ok";
    renderSummary(data.summary);
    renderProjects(data.projects);
  } catch (e) {
    banner.textContent = `⚠️ ${e.message} — will retry in 5s`;
    banner.className = "banner banner-error";
  }
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(refresh, 5000);
}

async function continuePipeline(pid) {
  try {
    const res = await fetch(`${window.api.baseUrl}/api/pipeline/continue/${pid}`, { method: "POST" });
    if (!res.ok) {
      const t = await res.text();
      throw new Error("HTTP " + res.status + ": " + t.slice(0, 120));
    }
    await refresh();
  } catch (e) {
    alert("Continue failed: " + e.message);
  }
}

async function cancelPipeline(pid) {
  if (!confirm(`Cancel pipeline for project #${pid}?\n\nCurrent stage will finish but no more stages will run.`)) return;
  try {
    const res = await fetch(`${window.api.baseUrl}/api/pipeline/cancel/${pid}`, { method: "POST" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    await refresh();
  } catch (e) {
    alert("Cancel failed: " + e.message);
  }
}

refresh();
