// Dashboard page logic

const banner = document.getElementById("status-banner");
const healthInfo = document.getElementById("health-info");
const projectCount = document.getElementById("project-count");
const projectList = document.getElementById("project-list");
const form = document.getElementById("create-form");
const titleInput = document.getElementById("movie-title");
const createMsg = document.getElementById("create-msg");

async function refreshAll() {
  try {
    const health = await window.api.health();
    banner.textContent = `✅ Backend online — v${health.version}`;
    banner.className = "banner banner-ok";
    healthInfo.textContent = `Connected to ${window.api.baseUrl}`;
  } catch (e) {
    banner.textContent = `⚠️ Backend offline. Start it with: uvicorn backend.app.main:app --reload --port 8000`;
    banner.className = "banner banner-error";
    healthInfo.textContent = `Error: ${e.message}`;
  }

  try {
    const projects = await window.api.listProjects();
    projectCount.textContent = `${projects.length} project(s)`;
    projectList.innerHTML = "";
    if (projects.length === 0) {
      projectList.innerHTML = '<li class="muted">No projects yet. Create one above.</li>';
    } else {
      projects.forEach((p) => {
        const li = document.createElement("li");
        li.innerHTML = `
          <span class="proj-id">#${p.id}</span>
          <span class="proj-title">${p.movie_title}</span>
          <span class="proj-status status-${p.status}">${p.status}</span>
          <span class="proj-date muted">${new Date(p.created_at).toLocaleString()}</span>
        `;
        projectList.appendChild(li);
      });
    }
  } catch (e) {
    projectCount.textContent = "Could not load projects — backend offline?";
  }
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const title = titleInput.value.trim();
  if (!title) return;
  createMsg.textContent = "Creating…";
  try {
    const p = await window.api.createProject(title);
    createMsg.textContent = `✅ Created project #${p.id}`;
    titleInput.value = "";
    refreshAll();
  } catch (e) {
    createMsg.textContent = `❌ Failed: ${e.message}`;
  }
});

refreshAll();

// ---------- Auto-ensure worker is running ----------

async function ensureWorkerRunning() {
  try {
    const res = await window.api.ensureWorker();
    if (res && res.running) {
      console.log("Worker running (PID " + res.pid + ")");
    }
  } catch (e) {
    console.warn("ensureWorker failed:", e);
  }
}

ensureWorkerRunning();

