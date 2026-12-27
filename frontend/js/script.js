// Script page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const projectStatus = document.getElementById("project-status");
const generateBtn = document.getElementById("generate-btn");
const regenerateBtn = document.getElementById("regenerate-btn");
const generateMsg = document.getElementById("generate-msg");
const resultsSection = document.getElementById("results-section");
const fullScriptBox = document.getElementById("full-script");
const durationEl = document.getElementById("duration-estimate");
const saveBtn = document.getElementById("save-btn");
const copyBtn = document.getElementById("copy-btn");
const downloadBtn = document.getElementById("download-btn");
const saveMsg = document.getElementById("save-msg");
const modeSelect = document.getElementById("script-mode");
const wpmSelect = document.getElementById("script-wpm");
const workingTargetSelect = document.getElementById("script-working-target");

// Persist the chosen script mode in localStorage so it survives refresh
const SCRIPT_MODE_KEY = "script_mode_pref";
function getPreferredMode() {
  try { return localStorage.getItem(SCRIPT_MODE_KEY) || "clip_synced"; }
  catch (e) { return "clip_synced"; }
}
function savePreferredMode(mode) {
  try { localStorage.setItem(SCRIPT_MODE_KEY, mode); } catch (e) {}
}

// Apply saved preference on load
if (modeSelect) {
  const saved = getPreferredMode();
  if (saved === "full_movie" || saved === "clip_synced") {
    modeSelect.value = saved;
  }
  modeSelect.addEventListener("change", () => savePreferredMode(modeSelect.value));
}

let currentProjectId = null;

function formatDuration(sec) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}m ${s}s`;
}

function renderSections(sections) {
  const el = document.getElementById("sections-list");
  el.innerHTML = "";
  (sections || []).forEach((s) => {
    const div = document.createElement("div");
    div.className = "mini-card";
    div.innerHTML = `
      <div><strong>${s.order}. ${s.heading}</strong> <span class="muted">(~${s.approx_duration_seconds}s)</span></div>
      <div>${s.narration}</div>
    `;
    el.appendChild(div);
  });
}

function showScript(script) {
  resultsSection.style.display = "block";
  fullScriptBox.value = script.full_script || "";
  durationEl.textContent = script.estimated_total_duration_seconds
    ? `— estimated ~${formatDuration(script.estimated_total_duration_seconds)}`
    : "";
  renderSections(script.sections);

  const notesEl = document.getElementById("source-notes-list");
  notesEl.innerHTML = "";
  (script.source_notes || []).forEach((n) => {
    const li = document.createElement("li");
    li.textContent = n;
    notesEl.appendChild(li);
  });
  if (!script.source_notes || script.source_notes.length === 0) {
    notesEl.innerHTML = '<li class="muted">None.</li>';
  }
  saveMsg.textContent = "";

  // Show word count vs target
  const wcEl = document.getElementById("word-count-info");
  if (wcEl) {
    const total = script.total_words || (script.full_script || "").split(/\s+/).filter(Boolean).length;
    const target = script.target_words;
    const matched = script.word_count_matched;
    let text = `${total} words`;
    if (target) {
      const diff = Math.abs(total - target);
      text += ` (target: ${target}, off by ${diff}`;
      text += matched ? " ✓" : " ⚠";
      text += ")";
    }
    wcEl.textContent = text;
    wcEl.style.color = matched ? "#4cd6a0" : (target ? "#fca5a5" : "");
  }
  // Show which mode the loaded script was generated in
  if (script.mode) {
    const modeTag = script.mode === "clip_synced" ? "clip-synced" : "full-movie";
    if (modeSelect) {
      // Reflect saved mode in the dropdown too
      modeSelect.value = script.mode;
    }
    generateMsg.textContent = (generateMsg.textContent || "") + ` (saved mode: ${modeTag})`;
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

async function loadScript(projectId) {
  try {
    const res = await window.api.getScript(projectId);
    if (res.script) {
      showScript(res.script);
      generateMsg.textContent = `✅ Loaded saved script (status: ${res.status})`;
    } else {
      resultsSection.style.display = "none";
      generateMsg.textContent = res.error ? `⚠️ Previous run failed: ${res.error}` : "";
    }
  } catch (e) {
    resultsSection.style.display = "none";
    generateMsg.textContent = "";
  }
}

projectSelect.addEventListener("change", () => {
  currentProjectId = projectSelect.value || null;
  generateBtn.disabled = !currentProjectId;
  regenerateBtn.disabled = !currentProjectId;
  if (currentProjectId) {
    projectStatus.textContent = `Project #${currentProjectId} selected.`;
    loadScript(currentProjectId);
  } else {
    projectStatus.textContent = "";
    resultsSection.style.display = "none";
  }
});

generateBtn.addEventListener("click", async () => {
  if (!currentProjectId) return;
  generateBtn.disabled = true;
  regenerateBtn.disabled = true;
  generateMsg.textContent = "Generating script… 20–60 seconds. Uses 1 Gemini call.";
  resultsSection.style.display = "none";

  const chosenMode = modeSelect ? modeSelect.value : "full_movie";
  const modeLabel = chosenMode === "clip_synced" ? "clip-synced" : "full-movie";
  generateMsg.textContent = `Generating ${modeLabel} script… 20–60 seconds. Uses 1 Gemini call.`;
  const chosenWpm = wpmSelect ? parseFloat(wpmSelect.value) : null;
  const chosenWorking = workingTargetSelect ? parseFloat(workingTargetSelect.value) : null;
  try {
    const res = await window.api.generateScript(currentProjectId, chosenMode, chosenWpm, chosenWorking);
    const usedMode = (res.script && res.script.mode) || chosenMode;
    const resScript = res.script || {};
    const totalW = resScript.total_words || 0;
    const targetW = resScript.target_words || chosenWpm;
    const workingFinal = resScript.working_target_final;
    const matched = resScript.word_count_matched;
    const attempts = resScript.word_count_attempts ? resScript.word_count_attempts.length : 0;
    let genText = `✅ ${usedMode === "clip_synced" ? "Clip-synced" : "Full-movie"} script generated — ${totalW} words`;
    if (targetW) {
      const diff = Math.abs(totalW - targetW);
      genText += ` (target: ${targetW}, off by ${diff}${matched ? " ✓" : " ⚠"})`;
    }
    if (attempts > 1) {
      genText += ` · auto-adjusted ${attempts}x`;
      if (workingFinal) genText += ` · used working target ${workingFinal}`;
    }
    generateMsg.textContent = genText;
    showScript(res.script);
  } catch (e) {
    generateMsg.textContent = `❌ ${e.message}`;
  } finally {
    generateBtn.disabled = false;
    regenerateBtn.disabled = false;
  }
});

regenerateBtn.addEventListener("click", () => {
  generateBtn.click();
});

saveBtn.addEventListener("click", async () => {
  if (!currentProjectId) return;
  const newText = fullScriptBox.value.trim();
  if (!newText) {
    saveMsg.textContent = "❌ Script cannot be empty.";
    return;
  }
  saveBtn.disabled = true;
  saveMsg.textContent = "Saving…";
  try {
    await window.api.updateScript(currentProjectId, newText);
    saveMsg.textContent = "✅ Edits saved. TTS will use this version.";
  } catch (e) {
    saveMsg.textContent = `❌ ${e.message}`;
  } finally {
    saveBtn.disabled = false;
  }
});

copyBtn.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(fullScriptBox.value);
    saveMsg.textContent = "✅ Copied to clipboard.";
  } catch (e) {
    saveMsg.textContent = "❌ Copy failed — select the text and use Ctrl+C manually.";
  }
});

downloadBtn.addEventListener("click", () => {
  const blob = new Blob([fullScriptBox.value], { type: "text/plain" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `recap-script-project-${currentProjectId}.txt`;
  a.click();
  URL.revokeObjectURL(url);
  saveMsg.textContent = "✅ Downloaded.";
});

loadProjects();

// ---------- wpm setting sync with backend (persists across devices) ----------

async function loadWpmFromBackend() {
  try {
    const r = await window.api.getScriptTargetWords();
    if (r && typeof r.target_words === "number" && wpmSelect) {
      const opts = [...wpmSelect.options].map(o => parseFloat(o.value));
      const closest = opts.reduce((a, b) => Math.abs(b - r.target_words) < Math.abs(a - r.target_words) ? b : a);
      wpmSelect.value = String(closest);
    }
  } catch (e) {
    console.warn("loadTargetWords failed:", e);
  }
}

if (wpmSelect) {
  wpmSelect.addEventListener("change", async () => {
    const target_words = parseFloat(wpmSelect.value);
    try {
      await window.api.setScriptTargetWords(target_words);
      const wpmHint = document.getElementById("wpm-hint");
      if (wpmHint) {
        wpmHint.textContent = `Saved: ${target_words} words target — persists across devices.`;
        wpmHint.style.color = "#4cd6a0";
        setTimeout(() => { wpmHint.style.color = ""; }, 2500);
      }
    } catch (e) {
      console.error("saveTargetWords failed:", e);
      const wpmHint = document.getElementById("wpm-hint");
      if (wpmHint) {
        wpmHint.textContent = "Failed to save: " + e.message;
        wpmHint.style.color = "#ff7b7b";
      }
    }
  });
  // Load persisted value on page open
  loadWpmFromBackend();
}

// ---------- Working target (fine-tune) sync ----------

async function loadWorkingTargetFromBackend() {
  try {
    const r = await window.api.getScriptWorkingTarget();
    if (r && typeof r.working_target === "number" && r.working_target > 0 && workingTargetSelect) {
      const opts = [...workingTargetSelect.options].map(o => parseFloat(o.value));
      const closest = opts.reduce((a, b) => Math.abs(b - r.working_target) < Math.abs(a - r.working_target) ? b : a);
      workingTargetSelect.value = String(closest);
    } else if (wpmSelect && workingTargetSelect) {
      // working_target setting is 0/empty → default to same as target
      workingTargetSelect.value = wpmSelect.value;
    }
  } catch (e) {
    console.warn("loadWorkingTarget failed:", e);
  }
}

if (workingTargetSelect) {
  workingTargetSelect.addEventListener("change", async () => {
    const wt = parseFloat(workingTargetSelect.value);
    try {
      await window.api.setScriptWorkingTarget(wt);
      const hint = document.getElementById("working-target-hint");
      if (hint) {
        hint.textContent = `Saved: working target ${wt}. System may adjust if needed.`;
        hint.style.color = "#4cd6a0";
        setTimeout(() => { hint.style.color = ""; }, 2500);
      }
    } catch (e) {
      console.error("saveWorkingTarget failed:", e);
    }
  });
  loadWorkingTargetFromBackend();
}

// When target_words changes, sync working_target to match (if it was equal to old target)
if (wpmSelect && workingTargetSelect) {
  let previousTarget = wpmSelect.value;
  wpmSelect.addEventListener("change", () => {
    const newTarget = wpmSelect.value;
    if (workingTargetSelect.value === previousTarget) {
      workingTargetSelect.value = newTarget;
      // Also save working target
      window.api.setScriptWorkingTarget(parseFloat(newTarget)).catch(() => {});
    }
    previousTarget = newTarget;
  });
}

