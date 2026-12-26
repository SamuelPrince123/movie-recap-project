// TTS page logic
const banner = document.getElementById("status-banner");
const projectSelect = document.getElementById("project-select");
const projectStatus = document.getElementById("project-status");
const voiceSelect = document.getElementById("voice-select");
const rateSelect = document.getElementById("rate-select");
const pitchSelect = document.getElementById("pitch-select");
const generateBtn = document.getElementById("generate-btn");
const generateMsg = document.getElementById("generate-msg");
const resultsSection = document.getElementById("results-section");
const audioMeta = document.getElementById("audio-meta");
const audioPlayer = document.getElementById("audio-player");
const downloadLink = document.getElementById("download-link");

let currentProjectId = null;

function humanSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function groupVoicesByLocale(voices) {
  // Build a friendly label like "en-CA-LiamNeural — Male (US)"
  return voices.map((v) => {
    const shortLocale = v.locale.replace("en-", "");
    return {
      value: v.name,
      label: `${v.name} — ${v.gender} (${shortLocale})`,
    };
  });
}

async function loadVoices() {
  let res = null;
  let lastErr = null;
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      res = await window.api.listTTSVoices();
      break;
    } catch (e) {
      lastErr = e;
      if (attempt < 2) await new Promise((r) => setTimeout(r, 2000));
    }
  }
  if (!res) throw lastErr || new Error("Could not load voices");
  try {
    const opts = groupVoicesByLocale(res.voices || []);
    voiceSelect.innerHTML = "";
    opts.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.value;
      opt.textContent = o.label;
      voiceSelect.appendChild(opt);
    });
    // Default to a good narration voice
    const preferred = "en-CA-LiamNeural";
    if (opts.some((o) => o.value === preferred)) {
      voiceSelect.value = preferred;
    }
  } catch (e) {
    voiceSelect.innerHTML = '<option value="">Could not load voices</option>';
    generateMsg.textContent = `⚠️ Could not load voices: ${e.message}`;
  }
}

async function loadProjects() {
  let list = null;
  let lastErr = null;
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      list = await window.api.listProjects();
      break;
    } catch (e) {
      lastErr = e;
      if (attempt < 2) await new Promise((r) => setTimeout(r, 2000));
    }
  }
  try {
    if (!list) throw lastErr || new Error("Could not load projects");
    const arr = list;
    projectSelect.innerHTML = '<option value="">— select a project —</option>';
    arr.forEach((p) => {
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

async function loadTTS(projectId) {
  try {
    const res = await window.api.getTTS(projectId);
    if (res.tts) {
      showResult(res.tts, projectId);
      generateMsg.textContent = `✅ Loaded saved audio (status: ${res.status})`;
    } else {
      resultsSection.style.display = "none";
      generateMsg.textContent = res.error ? `⚠️ Previous run failed: ${res.error}` : "";
    }
  } catch (e) {
    resultsSection.style.display = "none";
    generateMsg.textContent = "";
  }
}

function showResult(tts, projectId) {
  resultsSection.style.display = "block";
  audioMeta.textContent =
    `Voice: ${tts.voice} · Rate: ${tts.rate} · Pitch: ${tts.pitch} · ` +
    `${humanSize(tts.audio_size_bytes)} · ${tts.text_length} chars of text`;

  const url = window.api.ttsAudioUrl(projectId);
  audioPlayer.src = url;
  audioPlayer.load();

  downloadLink.href = url;
  downloadLink.setAttribute("download", `narration-project-${projectId}.mp3`);
}

projectSelect.addEventListener("change", () => {
  currentProjectId = projectSelect.value || null;
  generateBtn.disabled = !currentProjectId;
  if (currentProjectId) {
    projectStatus.textContent = `Project #${currentProjectId} selected.`;
    loadTTS(currentProjectId);
  } else {
    projectStatus.textContent = "";
    resultsSection.style.display = "none";
  }
});

generateBtn.addEventListener("click", async () => {
  if (!currentProjectId) return;
  const voice = voiceSelect.value;
  const rate = rateSelect.value;
  const pitch = pitchSelect.value;
  if (!voice) {
    generateMsg.textContent = "❌ Pick a voice first.";
    return;
  }
  generateBtn.disabled = true;
  generateMsg.textContent = "Generating narration… 5–30 seconds. Free, no quota.";
  resultsSection.style.display = "none";

  try {
    // Retry once on transient "Failed to fetch" (uvicorn reload, network blip)
    let res = null;
    let lastErr = null;
    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        res = await window.api.generateTTS(currentProjectId, voice, rate, pitch);
        break;
      } catch (err) {
        lastErr = err;
        const msg = (err && err.message) || String(err);
        const isNetwork = /failed to fetch|network/i.test(msg);
        if (!isNetwork || attempt === 2) break;
        generateMsg.textContent = `⚠️ Network hiccup — retrying (${attempt + 1}/2)…`;
        await new Promise((r) => setTimeout(r, 2000));
      }
    }
    if (!res) throw lastErr || new Error("Unknown error");
    generateMsg.textContent = `✅ Narration generated.`;
    showResult(res.tts, currentProjectId);
  } catch (e) {
    let msg = e.message || String(e);
    if (/failed to fetch/i.test(msg)) {
      msg += " — the backend may have been restarting. Try clicking Generate again.";
    }
    generateMsg.textContent = `❌ ${msg}`;
  } finally {
    generateBtn.disabled = false;
  }
});

(async function init() {
  await loadVoices();
  await loadProjects();
})();
