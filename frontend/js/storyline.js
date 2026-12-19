// Storyline page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const projectStatus = document.getElementById("project-status");
const buildBtn = document.getElementById("build-btn");
const buildMsg = document.getElementById("build-msg");
const resultsSection = document.getElementById("results-section");

function fillList(id, items, emptyText) {
  const el = document.getElementById(id);
  el.innerHTML = "";
  if (!items || items.length === 0) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = emptyText || "None.";
    el.appendChild(li);
    return;
  }
  items.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    el.appendChild(li);
  });
}

function showResults(s) {
  resultsSection.style.display = "block";

  // Mismatch warning
  const warning = document.getElementById("clip-warning");
  if (s.clip_matches_movie === false) {
    warning.style.display = "block";
    warning.textContent =
      "⚠️ Note: the uploaded clip does NOT appear to belong to this movie. Storyline below is built from online research only.";
  } else {
    warning.style.display = "none";
  }

  document.getElementById("movie-title-text").textContent = s.movie_title || "—";
  document.getElementById("logline-text").textContent = s.logline || "—";

  // Characters
  const charsEl = document.getElementById("characters-list");
  charsEl.innerHTML = "";
  (s.characters || []).forEach((c) => {
    const div = document.createElement("div");
    div.className = "mini-card";
    div.innerHTML = `
      <div><strong>${c.name}</strong> <span class="muted">(${c.role})</span></div>
      <div class="muted">Background: ${c.background}</div>
      <div class="muted">Arc: ${c.arc}</div>
    `;
    charsEl.appendChild(div);
  });
  if (!s.characters || s.characters.length === 0) {
    charsEl.innerHTML = '<p class="muted">No characters.</p>';
  }

  // Acts
  const actsEl = document.getElementById("acts-list");
  actsEl.innerHTML = "";
  (s.acts || []).forEach((a) => {
    const div = document.createElement("div");
    div.className = "mini-card";
    const clipFlag = a.is_shown_in_clip ? "🎬 In clip" : "";
    const confClass = "conf-" + (a.confidence || "low").toLowerCase();
    div.innerHTML = `
      <div><strong>Act ${a.order}: ${a.title}</strong>
        <span class="conf-badge ${confClass}">${a.confidence}</span>
        <span class="muted"> ${clipFlag}</span>
      </div>
      <div>${a.description}</div>
    `;
    actsEl.appendChild(div);
  });

  document.getElementById("climax-text").textContent = s.climax || "—";
  document.getElementById("ending-text").textContent = s.ending || "—";

  fillList("themes-list", s.themes, "No themes listed.");
  fillList("uncertainties-list", s.uncertainties, "No uncertainties listed.");

  const notesCard = document.getElementById("notes-card");
  if (s.notes && s.notes.trim()) {
    notesCard.style.display = "block";
    document.getElementById("notes-text").textContent = s.notes;
  } else {
    notesCard.style.display = "none";
  }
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

async function loadStoryline(projectId) {
  try {
    const res = await window.api.getStoryline(projectId);
    if (res.storyline) {
      showResults(res.storyline);
      buildMsg.textContent = `✅ Loaded saved storyline (status: ${res.status})`;
    } else {
      resultsSection.style.display = "none";
      buildMsg.textContent = res.error ? `⚠️ Previous run failed: ${res.error}` : "";
    }
  } catch (e) {
    resultsSection.style.display = "none";
    buildMsg.textContent = "";
  }
}

projectSelect.addEventListener("change", () => {
  const id = projectSelect.value;
  buildBtn.disabled = !id;
  if (id) {
    projectStatus.textContent = `Project #${id} selected.`;
    loadStoryline(id);
  } else {
    projectStatus.textContent = "";
    resultsSection.style.display = "none";
  }
});

buildBtn.addEventListener("click", async () => {
  const id = projectSelect.value;
  if (!id) return;
  buildBtn.disabled = true;
  buildMsg.textContent = "Building storyline… this can take 15–40 seconds.";
  resultsSection.style.display = "none";

  try {
    const res = await window.api.buildStoryline(id);
    buildMsg.textContent = `✅ Storyline built.`;
    showResults(res.storyline);
  } catch (e) {
    buildMsg.textContent = `❌ ${e.message}`;
  } finally {
    buildBtn.disabled = false;
  }
});

loadProjects();
