// Comparison page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const projectStatus = document.getElementById("project-status");
const compareBtn = document.getElementById("compare-btn");
const compareMsg = document.getElementById("compare-msg");
const resultsSection = document.getElementById("results-section");

function fillList(id, items, emptyText) {
  const el = document.getElementById(id);
  el.innerHTML = "";
  if (!items || items.length === 0) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = emptyText;
    el.appendChild(li);
    return;
  }
  items.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    el.appendChild(li);
  });
}

function showResults(c) {
  resultsSection.style.display = "block";

  document.getElementById("summary-text").textContent = c.summary || "—";

  const badge = document.getElementById("confidence-badge");
  const conf = (c.overall_confidence || "—").toLowerCase();
  badge.textContent = conf;
  badge.className = "conf-badge conf-" + conf;

  fillList("matches-list", c.confirmed_matches, "No confirmed matches.");
  fillList("additional-list", c.additional_from_research, "None.");
  fillList("missing-list", c.missing_from_research, "None.");
  fillList("unverified-list", c.unverified, "None.");

  const conflictsEl = document.getElementById("conflicts-list");
  conflictsEl.innerHTML = "";
  if (!c.conflicts || c.conflicts.length === 0) {
    conflictsEl.innerHTML = '<p class="muted">No conflicts detected.</p>';
  } else {
    c.conflicts.forEach((x) => {
      const div = document.createElement("div");
      div.className = "mini-card";
      div.innerHTML = `
        <div><strong>Topic:</strong> ${x.topic}</div>
        <div><strong>Clip says:</strong> ${x.clip_says}</div>
        <div><strong>Research says:</strong> ${x.research_says}</div>
        <div><strong>Resolution:</strong> <code>${x.resolution}</code></div>
        <div class="muted">${x.notes}</div>
      `;
      conflictsEl.appendChild(div);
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

async function loadComparison(projectId) {
  try {
    const res = await window.api.getComparison(projectId);
    if (res.comparison) {
      showResults(res.comparison);
      compareMsg.textContent = `✅ Loaded saved comparison (status: ${res.status})`;
    } else {
      resultsSection.style.display = "none";
      compareMsg.textContent = res.error ? `⚠️ Previous run failed: ${res.error}` : "";
    }
  } catch (e) {
    resultsSection.style.display = "none";
    compareMsg.textContent = "";
  }
}

projectSelect.addEventListener("change", () => {
  const id = projectSelect.value;
  compareBtn.disabled = !id;
  if (id) {
    projectStatus.textContent = `Project #${id} selected.`;
    loadComparison(id);
  } else {
    projectStatus.textContent = "";
    resultsSection.style.display = "none";
  }
});

compareBtn.addEventListener("click", async () => {
  const id = projectSelect.value;
  if (!id) return;
  compareBtn.disabled = true;
  compareMsg.textContent = "Comparing… this can take 5–20 seconds.";
  resultsSection.style.display = "none";

  try {
    const res = await window.api.compareProject(id);
    compareMsg.textContent = `✅ Comparison complete.`;
    showResults(res.comparison);
  } catch (e) {
    compareMsg.textContent = `❌ ${e.message}`;
  } finally {
    compareBtn.disabled = false;
  }
});

loadProjects();
