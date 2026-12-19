// Upload page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const quickForm = document.getElementById("quick-create-form");
const quickTitle = document.getElementById("quick-title");
const fileInput = document.getElementById("file-input");
const fileInfo = document.getElementById("file-info");
const uploadBtn = document.getElementById("upload-btn");
const progressFill = document.getElementById("progress-fill");
const progressText = document.getElementById("progress-text");
const uploadResult = document.getElementById("upload-result");

const MAX_BYTES = 500 * 1024 * 1024; // 500 MB

function humanSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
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
    banner.textContent = "✅ Backend online. Pick a project and a file.";
    banner.className = "banner banner-ok";
  } catch (e) {
    banner.textContent = `⚠️ Backend offline: ${e.message}`;
    banner.className = "banner banner-error";
  }
}

projectSelect.addEventListener("change", () => {
  uploadBtn.disabled = !(projectSelect.value && fileInput.files.length > 0);
});

quickForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const title = quickTitle.value.trim();
  if (!title) return;
  try {
    const p = await window.api.createProject(title);
    await loadProjects();
    projectSelect.value = String(p.id);
    quickTitle.value = "";
    projectSelect.dispatchEvent(new Event("change"));
  } catch (err) {
    banner.textContent = `❌ Could not create project: ${err.message}`;
    banner.className = "banner banner-error";
  }
});

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (!file) {
    fileInfo.textContent = "No file selected.";
    uploadBtn.disabled = true;
    return;
  }
  if (file.size > MAX_BYTES) {
    fileInfo.textContent = `⚠️ File is ${humanSize(file.size)} — exceeds the ${humanSize(MAX_BYTES)} limit.`;
    uploadBtn.disabled = true;
    return;
  }
  fileInfo.textContent = `${file.name} — ${humanSize(file.size)}`;
  uploadBtn.disabled = !projectSelect.value;
});

uploadBtn.addEventListener("click", async () => {
  const projectId = projectSelect.value;
  const file = fileInput.files[0];
  if (!projectId || !file) return;

  uploadBtn.disabled = true;
  progressFill.style.width = "0%";
  progressText.textContent = "Starting upload…";
  uploadResult.textContent = "";

  try {
    const result = await window.api.uploadClip(projectId, file, (pct) => {
      progressFill.style.width = `${pct}%`;
      progressText.textContent = `Uploading… ${pct}%`;
    });
    progressFill.style.width = "100%";
    progressText.textContent = "Upload complete ✅";
    uploadResult.textContent =
      `Saved as ${result.saved_as} (${humanSize(result.size_bytes)}) for project #${result.project_id}`;
    // Refresh project list so the status column updates
    loadProjects();
  } catch (err) {
    progressText.textContent = `❌ Upload failed: ${err.message}`;
    uploadBtn.disabled = false;
  }
});

loadProjects();
