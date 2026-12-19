// Analysis page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const projectStatus = document.getElementById("project-status");
const analyzeBtn = document.getElementById("analyze-btn");
const analyzeMsg = document.getElementById("analyze-msg");
const resultsSection = document.getElementById("results-section");

function showResults(analysis) {
  resultsSection.style.display = "block";
  document.getElementById("summary-text").textContent = analysis.summary || "—";

  // Characters
  const charsEl = document.getElementById("characters-list");
  charsEl.innerHTML = "";
  (analysis.characters || []).forEach((c) => {
    const div = document.createElement("div");
    div.className = "mini-card";
    div.innerHTML = `
      <strong>${c.name_or_description}</strong>
      <span class="muted"> (confidence: ${c.confidence})</span>
      <div class="muted">Appearance: ${c.physical_appearance}</div>
      <div class="muted">Clothing: ${c.clothing}</div>
      <div class="muted">Distinguishing: ${c.distinguishing_features}</div>
    `;
    charsEl.appendChild(div);
  });
  if (!analysis.characters || analysis.characters.length === 0) {
    charsEl.innerHTML = '<p class="muted">No characters identified.</p>';
  }

  // Locations
  const locEl = document.getElementById("locations-list");
  locEl.innerHTML = "";
  (analysis.locations || []).forEach((l) => {
    const li = document.createElement("li");
    li.textContent = l;
    locEl.appendChild(li);
  });

  // Scenes
  const scenesEl = document.getElementById("scenes-list");
  scenesEl.innerHTML = "";
  (analysis.scenes || []).forEach((s) => {
    const div = document.createElement("div");
    div.className = "mini-card";
    div.innerHTML = `
      <strong>Scene ${s.order}</strong>
      <span class="muted"> (${s.approx_start_seconds}s – ${s.approx_end_seconds}s)</span>
      <div>Location: ${s.location}</div>
      <div>Characters: ${(s.characters_present || []).join(", ") || "—"}</div>
      <div>Action: ${s.action}</div>
      <div class="muted">Objects: ${(s.important_objects || []).join(", ") || "—"}</div>
    `;
    scenesEl.appendChild(div);
  });

  // Events
  const eventsEl = document.getElementById("events-list");
  eventsEl.innerHTML = "";
  (analysis.events_chronological || []).forEach((e) => {
    const li = document.createElement("li");
    li.textContent = e;
    eventsEl.appendChild(li);
  });

  // Visible facts, inferred, cannot determine
  const fillList = (id, arr) => {
    const el = document.getElementById(id);
    el.innerHTML = "";
    (arr || []).forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      el.appendChild(li);
    });
  };
  fillList("visible-facts", analysis.visible_facts);
  fillList("inferred-list", analysis.inferred);
  fillList("cannot-list", analysis.cannot_determine);
}

async function loadProjects() {
  try {
    const list = await window.api.listProjects();
    projectSelect.innerHTML = '<option value="">— select a project —</option>';
    list.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `#${p.id} — ${p.movie_title} (${p.status})`;
      projectSelect.appendChild(opt);
    });
    banner.textContent = "✅ Backend online.";
    banner.className = "banner banner-ok";
  } catch (e) {
    banner.textContent = `⚠️ Backend offline: ${e.message}`;
    banner.className = "banner banner-error";
  }
}

async function loadAnalysis(projectId) {
  try {
    const res = await window.api.getAnalysis(projectId);
    if (res.analysis) {
      showResults(res.analysis);
      analyzeMsg.textContent = `✅ Loaded saved analysis (status: ${res.status})`;
    } else {
      resultsSection.style.display = "none";
      analyzeMsg.textContent = res.error ? `⚠️ Previous run failed: ${res.error}` : "";
    }
  } catch (e) {
    // 404 = no analysis yet — that's fine
    resultsSection.style.display = "none";
    analyzeMsg.textContent = "";
  }
}

projectSelect.addEventListener("change", () => {
  const id = projectSelect.value;
  analyzeBtn.disabled = !id;
  if (id) {
    projectStatus.textContent = `Project #${id} selected.`;
    loadAnalysis(id);
  } else {
    projectStatus.textContent = "";
    resultsSection.style.display = "none";
  }
});

analyzeBtn.addEventListener("click", async () => {
  const id = projectSelect.value;
  if (!id) return;
  analyzeBtn.disabled = true;
  analyzeMsg.textContent = "Analyzing… this can take 20–90 seconds. Please wait.";
  resultsSection.style.display = "none";

  try {
    const res = await window.api.analyzeProject(id);
    analyzeMsg.textContent = `✅ Analysis complete.`;
    showResults(res.analysis);
  } catch (e) {
    analyzeMsg.textContent = `❌ ${e.message}`;
  } finally {
    analyzeBtn.disabled = false;
  }
});

loadProjects();
