// Video processing page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const projectStatus = document.getElementById("project-status");
const queueBtn = document.getElementById("queue-btn");
const queueMsg = document.getElementById("queue-msg");
const jobStatus = document.getElementById("job-status");
const jobDetails = document.getElementById("job-details");
const resultsSection = document.getElementById("results-section");
const videoMeta = document.getElementById("video-meta");
const videoPlayer = document.getElementById("video-player");
const downloadLink = document.getElementById("download-link");
const youtubeSection = document.getElementById("youtube-section");
const ytTitle = document.getElementById("yt-title");
const ytDesc = document.getElementById("yt-desc");
const ytUploaderLink = document.getElementById("yt-uploader-link");
const ytCopyTitle = document.getElementById("yt-copy-title");
const ytCopyDesc = document.getElementById("yt-copy-desc");
const ytCopyMsg = document.getElementById("yt-copy-msg");
const publishBtn = document.getElementById("publish-btn");
const publishMsg = document.getElementById("publish-msg");

let currentProjectId = null;
let pollTimer = null;

function humanSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDuration(sec) {
  if (sec == null) return "—";
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}m ${s}s`;
}

function stopPolling() {
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

async function loadYoutubeMetadata(projectId) {
  try {
    const meta = await window.api.getYoutubeMetadata(projectId);
    ytTitle.value = meta.suggested_title || "";
    ytDesc.value = meta.suggested_description || "";
    ytUploaderLink.href = meta.uploader_url || "https://samuelprince123.github.io/chess/";
    youtubeSection.style.display = "block";
    ytCopyMsg.textContent = "";
  } catch (e) {
    ytCopyMsg.textContent = `⚠️ Could not load YouTube metadata: ${e.message}`;
  }
}

async function refreshStatus() {
  if (!currentProjectId) return;
  try {
    const res = await window.api.getVideoStatus(currentProjectId);
    jobStatus.textContent = res.status;

    if (res.status === "pending") {
      jobDetails.textContent = "Waiting for the local worker to pick this up…";
    } else if (res.status === "processing") {
      jobDetails.textContent = "Worker is processing — downloading, running FFmpeg, uploading. Takes 30–90 seconds.";
    } else if (res.status === "completed" && res.result) {
      jobDetails.textContent =
        `Done. Clip: ${formatDuration(res.result.clip_duration)} · ` +
        `Narration: ${formatDuration(res.result.narration_duration)} · ` +
        `Final: ${humanSize(res.result.final_size_bytes)}`;
      showVideo(res.result, currentProjectId);
      loadYoutubeMetadata(currentProjectId);
    } else if (res.status === "failed") {
      jobDetails.textContent = `❌ ${res.error || "Unknown error"}`;
    } else {
      jobDetails.textContent = "";
    }

    if (res.status === "pending" || res.status === "processing") {
      stopPolling();
      pollTimer = setTimeout(refreshStatus, 3000);
    }
  } catch (e) {
    jobStatus.textContent = "—";
    jobDetails.textContent = "";
  }
}

function showVideo(result, projectId) {
  resultsSection.style.display = "block";
  videoMeta.textContent =
    `Clip: ${formatDuration(result.clip_duration)} · ` +
    `Narration: ${formatDuration(result.narration_duration)} · ` +
    `File: ${humanSize(result.final_size_bytes)}`;

  const url = window.api.finalVideoUrl(projectId);
  videoPlayer.src = url;
  videoPlayer.load();

  downloadLink.href = url;
  downloadLink.setAttribute("download", `final-project-${projectId}.mp4`);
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

projectSelect.addEventListener("change", () => {
  stopPolling();
  currentProjectId = projectSelect.value || null;
  queueBtn.disabled = !currentProjectId;
  resultsSection.style.display = "none";
  youtubeSection.style.display = "none";
  if (currentProjectId) {
    projectStatus.textContent = `Project #${currentProjectId} selected.`;
    refreshStatus();
  } else {
    projectStatus.textContent = "";
    jobStatus.textContent = "—";
    jobDetails.textContent = "";
  }
});

queueBtn.addEventListener("click", async () => {
  if (!currentProjectId) return;
  queueBtn.disabled = true;
  queueMsg.textContent = "Queueing…";
  try {
    const res = await window.api.triggerVideoExport(currentProjectId);
    queueMsg.textContent = `✅ Job #${res.job_id} ${res.status}. ${res.message}`;
    refreshStatus();
  } catch (e) {
    queueMsg.textContent = `❌ ${e.message}`;
  } finally {
    queueBtn.disabled = false;
  }
});

async function copyToClipboard(text, confirmEl) {
  try {
    await navigator.clipboard.writeText(text);
    confirmEl.textContent = "✅ Copied to clipboard.";
  } catch (e) {
    confirmEl.textContent = "❌ Copy failed — select the text and use Ctrl+C.";
  }
}

ytCopyTitle.addEventListener("click", () => {
  copyToClipboard(ytTitle.value, ytCopyMsg);
});

ytCopyDesc.addEventListener("click", () => {
  copyToClipboard(ytDesc.value, ytCopyMsg);
});

// ---------- Publish to cloud button ----------

publishBtn.addEventListener("click", async () => {
  publishBtn.disabled = true;
  publishMsg.textContent = "Publishing… running git push (takes ~10–30 seconds). Please wait.";
  publishMsg.style.color = "";

  try {
    const res = await window.api.publishManifest();
    publishMsg.textContent = `✅ ${res.message} (${res.manifest_count} video(s) in manifest).`;
    publishMsg.style.color = "#4cd6a0";
  } catch (e) {
    publishMsg.textContent = `❌ ${e.message || e}`;
    publishMsg.style.color = "#ff7b7b";
  } finally {
    publishBtn.disabled = false;
  }
});

loadProjects();
