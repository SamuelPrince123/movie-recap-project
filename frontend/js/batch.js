// Batch import — folder picker + filename parsing + auto-project creation

const banner = document.getElementById("status-banner");
const folderInput = document.getElementById("folder-input");
const folderInfo = document.getElementById("folder-info");
const filesCard = document.getElementById("files-card");
const filesTbody = document.getElementById("files-tbody");
const actionCard = document.getElementById("action-card");
const startBatchBtn = document.getElementById("start-batch-btn");
const autoPipelineCheck = document.getElementById("auto-pipeline-check");
const batchProgress = document.getElementById("batch-progress");
const batchLog = document.getElementById("batch-log");
const defaultYearInput = document.getElementById("default-year-input");
const clearDefaultYearBtn = document.getElementById("clear-default-year");
const defaultYearMsg = document.getElementById("default-year-msg");

let currentDefaultYear = "";

let detectedFiles = [];
let batchRunning = false;

const VIDEO_EXT = /\.(mp4|mov|m4v|avi|wmv|flv|mkv|webm|mpg|mpeg|3gp|3gpp|ogv|ts)$/i;
const YEAR_RE = /\b(19|20)\d{2}\b/;
const SMALL_WORDS = new Set([
  "of", "the", "a", "an", "and", "or", "but", "in", "on", "at", "to",
  "for", "with", "by", "from", "as", "is", "vs",
]);
const NOISE_WORDS = new Set([
  "sample", "sampled", "clip", "cut", "cutted", "final", "edit", "edited",
  "v1", "v2", "v3", "copy", "new", "hd", "sd",
  "1080p", "720p", "480p", "360p", "4k", "2160p",
  "x264", "x265", "hevc", "aac", "mp4",
  "rip", "dvd", "bluray", "web", "webrip", "hdtv",
  "full", "movie", "official", "trailer", "teaser", "preview",
  "1080", "720", "480", "360",
  "captioned", "caption", "captions", "subtitled", "subtitle", "subtitles",
  "subs", "eng", "english", "hindi", "multi", "dual",
  "compressed", "encode", "encoded", "remux",
]);

function parseFilename(name) {
  let base = name.replace(/\.[^.]+$/, "");
  base = base.replace(/[_.\-]+/g, " ").replace(/\s+/g, " ").trim();

  // Extract "part N" suffix before cleaning (so it's not stripped as noise)
  let partLabel = "";
  const partMatch = base.match(/\bpart\s?(\d+)\b/i);
  if (partMatch) {
    partLabel = "Part " + partMatch[1];
    base = base.replace(partMatch[0], " ").replace(/\s+/g, " ").trim();
  }

  const yearMatch = base.match(YEAR_RE);
  if (!yearMatch) {
    let title = titleCase(cleanTitle(base));
    if (partLabel) title = title + " " + partLabel;
    return { title, year: "", raw: name };
  }

  const year = yearMatch[0];
  const yearIdx = yearMatch.index;
  let title = base.slice(0, yearIdx).trim();
  title = titleCase(cleanTitle(title));
  if (partLabel) title = title + " " + partLabel;

  return { title, year, raw: name };
}

function cleanTitle(s) {
  const words = s.split(/\s+/).filter(Boolean);
  while (words.length > 0) {
    const last = words[words.length - 1].toLowerCase();
    if (NOISE_WORDS.has(last) || /^\d+$/.test(last)) {
      words.pop();
    } else {
      break;
    }
  }
  return words.join(" ");
}

function titleCase(s) {
  const words = s.split(/\s+/);
  return words
    .map((w, i) => {
      if (!w) return w;
      if (!/[a-z]/.test(w)) return w;
      const lower = w.toLowerCase();
      if (i > 0 && i < words.length - 1 && SMALL_WORDS.has(lower)) return lower;
      return w[0].toUpperCase() + w.slice(1).toLowerCase();
    })
    .join(" ");
}

function humanSize(bytes) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / (1024 * 1024)).toFixed(2) + " MB";
}

folderInput.addEventListener("change", (e) => {
  const allFiles = [...e.target.files];
  const videos = allFiles.filter((f) => VIDEO_EXT.test(f.name));

  if (videos.length === 0) {
    banner.textContent = "No video files found in that folder.";
    banner.className = "banner banner-error";
    filesCard.style.display = "none";
    actionCard.style.display = "none";
    return;
  }

  detectedFiles = videos.map((f) => {
    const parsed = parseFilename(f.name);
    let year, yearSource;
    if (parsed.year) {
      year = parsed.year;
      yearSource = "filename";
    } else if (currentDefaultYear) {
      year = currentDefaultYear;
      yearSource = "default";
    } else {
      year = "";
      yearSource = "empty";
    }
    return { name: f.name, file: f, ...parsed, year, yearSource };
  });

  // Sort: year ascending, then title
  detectedFiles.sort((a, b) => {
    if (a.year && b.year && a.year !== b.year) return a.year.localeCompare(b.year);
    if (a.year && !b.year) return -1;
    if (!a.year && b.year) return 1;
    return a.title.localeCompare(b.title);
  });

  const totalSize = videos.reduce((s, f) => s + f.size, 0);
  folderInfo.textContent = `Found ${videos.length} video file(s) — total ${humanSize(totalSize)}.`;

  banner.textContent = "✅ Folder scanned — review the list below.";
  banner.className = "banner banner-ok";

  // Detect duplicate titles after parsing
  const titleGroups = {};
  detectedFiles.forEach((f) => {
    const key = f.title.toLowerCase();
    if (!titleGroups[key]) titleGroups[key] = [];
    titleGroups[key].push(f.name);
  });
  const dupes = Object.entries(titleGroups).filter(([, files]) => files.length > 1);

  if (videos.length > 20) {
    banner.textContent = `⚠️ ${videos.length} files detected — this will upload ${humanSize(totalSize)}. Consider removing some.`;
    banner.className = "banner";
  }
  if (dupes.length > 0) {
    const dupeNames = dupes.map(([t, files]) => `"${t}" (${files.length}x)`).join(", ");
    banner.textContent += ` ⚠️ Duplicate titles detected: ${dupeNames} — consider removing duplicates.`;
  }
  if (totalSize > 500 * 1024 * 1024) {
    banner.textContent += " Large folder — uploads may take a while.";
  }

  renderFiles();
  filesCard.style.display = "block";
  actionCard.style.display = "block";
});

function renderFiles() {
  filesTbody.innerHTML = "";
  detectedFiles.forEach((f, idx) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${idx + 1}</td>
      <td style="font-family:monospace;font-size:.78rem;max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${f.name}">${f.name}</td>
      <td>
        <input type="text" class="batch-title" data-idx="${idx}" value="${f.title}"
          style="width:100%;min-width:140px;padding:.3rem .5rem;background:#0f172a;color:#e2e8f0;border:1px solid #475569;border-radius:.25rem;">
      </td>
      <td>
        <input type="text" class="batch-year" data-idx="${idx}" value="${f.year}" placeholder="(year)"
          style="width:70px;padding:.3rem .5rem;background:#0f172a;color:#e2e8f0;border:1px solid #475569;border-radius:.25rem;">
      </td>
      <td class="muted">${humanSize(f.file.size)}</td>
      <td><button class="btn-small batch-remove" data-idx="${idx}" title="Remove">✕</button></td>
    `;
    filesTbody.appendChild(tr);
  });

  filesTbody.querySelectorAll(".batch-title").forEach((el) => {
    el.addEventListener("input", () => {
      detectedFiles[parseInt(el.dataset.idx, 10)].title = el.value;
    });
  });
  filesTbody.querySelectorAll(".batch-year").forEach((el) => {
    el.addEventListener("input", () => {
      const idx = parseInt(el.dataset.idx, 10);
      detectedFiles[idx].year = el.value.trim();
      detectedFiles[idx].yearSource = "user";
    });
  });
  filesTbody.querySelectorAll(".batch-remove").forEach((el) => {
    el.addEventListener("click", () => {
      detectedFiles.splice(parseInt(el.dataset.idx, 10), 1);
      renderFiles();
      if (detectedFiles.length === 0) {
        filesCard.style.display = "none";
        actionCard.style.display = "none";
        folderInfo.textContent = "";
      }
    });
  });
}

function addLog(line) {
  const li = document.createElement("li");
  li.textContent = line;
  batchLog.appendChild(li);
  batchLog.scrollTop = batchLog.scrollHeight;
}

async function startBatch() {
  if (batchRunning) return;
  if (detectedFiles.length === 0) return;

  batchRunning = true;
  startBatchBtn.disabled = true;
  folderInput.disabled = true;
  batchLog.innerHTML = "";
  batchProgress.textContent = "Starting batch…";

  const created = [];

  for (let i = 0; i < detectedFiles.length; i++) {
    const f = detectedFiles[i];
    const title = (f.title || "").trim();
    const year = (f.year || "").trim();
    if (!title) {
      addLog(`[${i + 1}/${detectedFiles.length}] SKIP — empty title for ${f.name}`);
      continue;
    }
    const movieTitle = year ? `${title} (${year})` : title;

    addLog(`[${i + 1}/${detectedFiles.length}] Creating project: ${movieTitle}`);
    let project;
    try {
      project = await window.api.createProject(movieTitle);
      addLog(`   ✓ Project #${project.id} created`);
    } catch (e) {
      addLog(`   ✗ Create failed: ${e.message}`);
      continue;
    }

    addLog(`   ↑ Uploading ${f.name} (${humanSize(f.file.size)})…`);
    let lastPct = 0;
    try {
      await window.api.uploadClip(project.id, f.file, (pct) => {
        if (pct >= lastPct + 25 || pct === 100) {
          addLog(`   …${pct}%`);
          lastPct = pct;
        }
      });
      addLog(`   ✓ Upload complete → #${project.id}`);
    } catch (e) {
      addLog(`   ✗ Upload failed: ${e.message}`);
      continue;
    }

    created.push({ project, file: f });
    batchProgress.textContent = `${i + 1}/${detectedFiles.length} — ${created.length} created`;
  }

  addLog("");
  addLog(`📊 Batch create + upload done: ${created.length}/${detectedFiles.length} successful`);

  if (created.length === 0) {
    addLog("No projects created — nothing to analyze.");
    batchRunning = false;
    startBatchBtn.disabled = false;
    folderInput.disabled = false;
    batchProgress.textContent = "Batch failed — 0 projects created.";
    return;
  }

  if (autoPipelineCheck && autoPipelineCheck.checked) {
    const ids = created.map((c) => c.project.id);
    addLog("Starting the full pipeline for uploaded projects…");
    batchProgress.textContent = "Starting pipeline…";
    try {
      const response = await fetch(window.api.baseUrl + "/api/pipeline/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_ids: ids }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || ("HTTP " + response.status));
      const enabled = new Set(result.enabled || []);
      const missing = ids.filter((id) => !enabled.has(id));
      addLog("Pipeline enabled for " + enabled.size + "/" + ids.length + " projects.");
      if (missing.length) {
        addLog("Could not enable: " + missing.map((id) => "#" + id).join(", "));
      }
      batchProgress.textContent = missing.length
        ? "Uploads done. Some projects could not start; see the log."
        : "Pipeline started. Open the Pipeline page to follow progress.";
    } catch (e) {
      addLog("Pipeline start failed: " + e.message);
      addLog("Uploads remain in the studio. Do not upload them again just to retry.");
      batchProgress.textContent = "Uploads done, but pipeline start failed.";
    }
  } else {
    addLog("Automatic pipeline start skipped.");
    batchProgress.textContent = "Uploads done. " + created.length + " projects ready.";
  }

  addLog("");
  addLog("Created projects:");
  created.forEach((c) => {
    addLog("   #" + c.project.id + " — " + c.project.movie_title);
  });
  addLog("Open Pipeline to see progress.");

  batchRunning = false;
  startBatchBtn.disabled = false;
  folderInput.disabled = false;
}

startBatchBtn.addEventListener("click", startBatch);

// ---------- Default year (persisted to backend, shared across devices) ----------

async function loadDefaultYearFromBackend() {
  try {
    const r = await window.api.getBatchDefaultYear();
    if (r && typeof r.year === "string") {
      currentDefaultYear = r.year;
      if (defaultYearInput) defaultYearInput.value = r.year;
    }
  } catch (e) {
    console.warn("loadDefaultYear failed:", e);
  }
}

async function saveDefaultYear(val) {
  const clean = String(val || "").replace(/\D/g, "").slice(0, 4);
  if (clean && (clean.length !== 4 || parseInt(clean, 10) < 1900 || parseInt(clean, 10) > 2100)) {
    if (defaultYearMsg) {
      defaultYearMsg.textContent = "Year must be 4 digits (1900-2100) or empty";
      defaultYearMsg.style.color = "#fca5a5";
    }
    return;
  }
  if (defaultYearMsg) {
    defaultYearMsg.textContent = "Saving…";
    defaultYearMsg.style.color = "";
  }
  try {
    await window.api.setBatchDefaultYear(clean);
    const previous = currentDefaultYear;
    currentDefaultYear = clean;
    if (defaultYearMsg) {
      defaultYearMsg.textContent = clean ? `Saved ${clean} — persists across devices.` : "Cleared.";
      defaultYearMsg.style.color = "#4cd6a0";
      setTimeout(() => { defaultYearMsg.textContent = ""; defaultYearMsg.style.color = ""; }, 2500);
    }
    // Update detected files that came from "default" or "empty" — NOT "filename" or "user"
    if (detectedFiles.length > 0) {
      let updated = 0;
      detectedFiles.forEach((f) => {
        if (f.yearSource === "default" || f.yearSource === "empty") {
          f.year = clean;
          f.yearSource = clean ? "default" : "empty";
          updated++;
        }
      });
      if (updated > 0) renderFiles();
    }
  } catch (e) {
    if (defaultYearMsg) {
      defaultYearMsg.textContent = "Save failed: " + e.message;
      defaultYearMsg.style.color = "#ff7b7b";
    }
  }
}

if (defaultYearInput) {
  defaultYearInput.addEventListener("input", () => {
    const clean = defaultYearInput.value.replace(/\D/g, "").slice(0, 4);
    defaultYearInput.value = clean;
    // Save immediately when 4 digits or empty
    if (clean === "" || clean.length === 4) saveDefaultYear(clean);
  });
  loadDefaultYearFromBackend();
}

if (clearDefaultYearBtn) {
  clearDefaultYearBtn.addEventListener("click", () => {
    if (defaultYearInput) defaultYearInput.value = "";
    saveDefaultYear("");
  });
}
