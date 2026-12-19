// Research page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const projectStatus = document.getElementById("project-status");
const researchBtn = document.getElementById("research-btn");
const researchMsg = document.getElementById("research-msg");
const resultsSection = document.getElementById("results-section");

function showResults(research) {
  resultsSection.style.display = "block";

  const overviewBox = document.getElementById("overview-box");
  const tmdb = research.tmdb;
  if (tmdb) {
    overviewBox.innerHTML = `
      <div><strong>${tmdb.title}</strong> (${tmdb.release_date || "—"})</div>
      <div class="muted">${tmdb.tagline || ""}</div>
      <div>${tmdb.overview || "—"}</div>
      <div class="muted">Runtime: ${tmdb.runtime_minutes || "—"} min · Rating: ${tmdb.rating || "—"} · Genres: ${(tmdb.genres || []).join(", ") || "—"}</div>
    `;
  } else {
    overviewBox.innerHTML = '<p class="muted">No TMDB data available.</p>';
  }

  const castBox = document.getElementById("cast-box");
  if (tmdb && tmdb.cast && tmdb.cast.length > 0) {
    castBox.innerHTML = "";
    if (tmdb.director && tmdb.director.length > 0) {
      const dir = document.createElement("div");
      dir.className = "mini-card";
      dir.innerHTML = `<strong>Director:</strong> ${tmdb.director.join(", ")}`;
      castBox.appendChild(dir);
    }
    tmdb.cast.forEach((c) => {
      const div = document.createElement("div");
      div.className = "mini-card";
      div.innerHTML = `<strong>${c.name}</strong> — ${c.character || "—"}`;
      castBox.appendChild(div);
    });
  } else {
    castBox.innerHTML = '<p class="muted">No cast data available.</p>';
  }

  document.getElementById("omdb-plot").textContent = (research.omdb && research.omdb.plot) || "—";
  document.getElementById("wikipedia-plot").textContent = research.wikipedia_plot || "—";

  const sourcesList = document.getElementById("sources-list");
  sourcesList.innerHTML = "";
  (research.sources || []).forEach((s) => {
    const li = document.createElement("li");
    li.textContent = s;
    sourcesList.appendChild(li);
  });

  const unverifiedList = document.getElementById("unverified-list");
  unverifiedList.innerHTML = "";
  if (!research.unverified || research.unverified.length === 0) {
    const li = document.createElement("li");
    li.textContent = "Nothing — all sources responded successfully.";
    unverifiedList.appendChild(li);
  } else {
    research.unverified.forEach((u) => {
      const li = document.createElement("li");
      li.textContent = u;
      unverifiedList.appendChild(li);
    });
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

async function loadResearch(projectId) {
  try {
    const res = await window.api.getResearch(projectId);
    if (res.research) {
      showResults(res.research);
      researchMsg.textContent = `✅ Loaded saved research (status: ${res.status})`;
    } else {
      resultsSection.style.display = "none";
      researchMsg.textContent = res.error ? `⚠️ Previous run failed: ${res.error}` : "";
    }
  } catch (e) {
    resultsSection.style.display = "none";
    researchMsg.textContent = "";
  }
}

projectSelect.addEventListener("change", () => {
  const id = projectSelect.value;
  researchBtn.disabled = !id;
  if (id) {
    projectStatus.textContent = `Project #${id} selected.`;
    loadResearch(id);
  } else {
    projectStatus.textContent = "";
    resultsSection.style.display = "none";
  }
});

researchBtn.addEventListener("click", async () => {
  const id = projectSelect.value;
  if (!id) return;
  researchBtn.disabled = true;
  researchMsg.textContent = "Researching… this can take 3–8 seconds.";
  resultsSection.style.display = "none";

  try {
    const res = await window.api.researchProject(id);
    researchMsg.textContent = `✅ Research complete.`;
    showResults(res.research);
  } catch (e) {
    researchMsg.textContent = `❌ ${e.message}`;
  } finally {
    researchBtn.disabled = false;
  }
});

loadProjects();
