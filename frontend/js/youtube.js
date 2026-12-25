// YouTube Upload Desk — adapted from the /chess/ uploader
// + IndexedDB persistence (queue survives page reload)
// + "Load from cloud" feature (reads manifest.json, fetches from B2)

const $ = (s) => document.querySelector(s);
const SCOPE = "https://www.googleapis.com/auth/youtube";
const CHUNK = 8 * 1024 * 1024;
const MANIFEST_URL = "https://samuelprince123.github.io/movie-recap-project/frontend/manifest.json";

const CATS = {
  1: "Film & Animation", 2: "Autos & Vehicles", 10: "Music", 15: "Pets & Animals",
  17: "Sports", 19: "Travel & Events", 20: "Gaming", 22: "People & Blogs",
  23: "Comedy", 24: "Entertainment", 25: "News & Politics", 26: "Howto & Style",
  27: "Education", 28: "Science & Technology", 29: "Nonprofits & Activism",
};
const LANGS = {
  en: "English", hi: "Hindi", es: "Spanish", fr: "French", de: "German",
  pt: "Portuguese", ar: "Arabic", bn: "Bengali", ur: "Urdu", ta: "Tamil",
  te: "Telugu", mr: "Marathi", gu: "Gujarati", ja: "Japanese", ko: "Korean",
  zh: "Chinese", ru: "Russian", id: "Indonesian", tr: "Turkish", it: "Italian",
};

const ls = {
  get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} },
};

const DEFAULT_CLIENT_ID = "180214590572-fk9mgq65k0eo4tpisbt7r05vmj2drubo.apps.googleusercontent.com";

function getClientId() {
  return (ls.get("cid") || DEFAULT_CLIENT_ID || "").trim();
}

// ---------- FFmpeg.wasm (lazy-loaded, only when music is used) ----------

let _ffmpegInstance = null;
let _ffmpegLoading = null;

async function getFFmpeg() {
  if (_ffmpegInstance) return _ffmpegInstance;
  if (_ffmpegLoading) return _ffmpegLoading;
  _ffmpegLoading = (async () => {
    const [{ FFmpeg }, { toBlobURL }] = await Promise.all([
      import("https://cdn.jsdelivr.net/npm/@ffmpeg/ffmpeg@0.12.15/+esm"),
      import("https://cdn.jsdelivr.net/npm/@ffmpeg/util@0.12.1/+esm"),
    ]);
    const ffmpeg = new FFmpeg();
    const baseURL = "https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.6/dist/esm";
    // Browsers refuse to construct a Web Worker from a cross-origin URL, so the
    // worker script is hosted on our own origin (frontend/js/ffmpeg/) and passed
    // via classWorkerURL. coreURL/wasmURL are loaded through blob URLs (allowed).
    const classWorkerURL = new URL("../js/ffmpeg/worker.js", location.href).href;
    await ffmpeg.load({
      coreURL: await toBlobURL(`${baseURL}/ffmpeg-core.js`, "text/javascript"),
      wasmURL: await toBlobURL(`${baseURL}/ffmpeg-core.wasm`, "application/wasm"),
      classWorkerURL,
    });
    _ffmpegInstance = ffmpeg;
    _ffmpegLoading = null;
    return ffmpeg;
  })();
  return _ffmpegLoading;
}

async function mixMusicWithVideo(videoFile, musicFile, volumePercent, onProgress) {
  const ffmpeg = await getFFmpeg();
  const { fetchFile } = await import("https://cdn.jsdelivr.net/npm/@ffmpeg/util@0.12.1/+esm");
  const vol = Math.max(0, Math.min(100, volumePercent ?? 30)) / 100;

  if (onProgress) onProgress("loading video…");
  await ffmpeg.writeFile("input.mp4", await fetchFile(videoFile));
  if (onProgress) onProgress("loading music…");
  await ffmpeg.writeFile("music.mp3", await fetchFile(musicFile));

  const progressCb = ({ progress }) => {
    if (onProgress && typeof progress === "number") {
      onProgress(`mixing… ${Math.min(100, Math.round(progress * 100))}%`);
    }
  };
  ffmpeg.on("progress", progressCb);

  try {
    await ffmpeg.exec([
      "-i", "input.mp4",
      "-stream_loop", "-1", "-i", "music.mp3",
      "-filter_complex",
      `[0:a]volume=1.0[voice];[1:a]volume=${vol}[bgm];[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0[a]`,
      "-map", "0:v",
      "-map", "[a]",
      "-c:v", "copy",
      "-c:a", "aac",
      "-b:a", "192k",
      "-shortest",
      "output.mp4",
    ]);
    const outputData = await ffmpeg.readFile("output.mp4");
    return new File([outputData], videoFile.name, { type: "video/mp4", lastModified: Date.now() });
  } finally {
    ffmpeg.off("progress", progressCb);
    try {
      await ffmpeg.deleteFile("input.mp4");
      await ffmpeg.deleteFile("music.mp3");
      await ffmpeg.deleteFile("output.mp4");
    } catch (_) {}
  }
}

let token = null, tokExp = 0, tokenClient = null, tokWaiters = [];
let queue = [], busy = false, uid = 0, wake = null, runMeta = null;

// ---------- Utilities ----------

const toast = (m, ms = 4000) => {
  const t = $("#toast");
  t.textContent = m;
  t.classList.remove("ud-hide");
  clearTimeout(toast.h);
  toast.h = setTimeout(() => t.classList.add("ud-hide"), ms);
};
const fmtSize = (b) => b > 1e9 ? (b / 1e9).toFixed(2) + " GB" : b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.round(b / 1e3) + " KB";
const fmtDur = (s) => {
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0");
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const online = async () => { while (!navigator.onLine) await sleep(1500); };
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

$("#cat").innerHTML = Object.entries(CATS).map(([k, v]) => `<option value="${k}"${k == 22 ? " selected" : ""}>${v}</option>`).join("");
$("#lang").innerHTML = '<option value="">Not set</option>' + Object.entries(LANGS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
$("#origin").textContent = location.origin;

// ---------- Tabs ----------

function showTab(name) {
  $("#p-upload").classList.toggle("ud-hide", name !== "upload");
  $("#p-settings").classList.toggle("ud-hide", name !== "settings");
  $("#tab-upload").classList.toggle("active", name === "upload");
  $("#tab-settings").classList.toggle("active", name === "settings");
}
$("#tab-upload").onclick = () => showTab("upload");
$("#tab-settings").onclick = () => showTab("settings");

// ---------- Auth ----------

$("#cid").value = getClientId();
$("#saveCid").onclick = () => {
  ls.set("cid", $("#cid").value.trim());
  initAuth();
  toast("Client ID saved");
};

function gsiReady() { window._gsi = true; initAuth(); }
window.gsiReady = gsiReady;

function initAuth() {
  const id = getClientId();
  if (!id || !window.google || !google.accounts) return;
  tokenClient = google.accounts.oauth2.initTokenClient({
    client_id: id,
    scope: SCOPE,
    callback: (r) => {
      const w = tokWaiters;
      tokWaiters = [];
      if (r.error) {
        w.forEach((x) => x.rej(new Error("Sign-in failed: " + r.error)));
        toast("Sign-in failed: " + r.error);
        return;
      }
      token = r.access_token;
      tokExp = Date.now() + (r.expires_in - 60) * 1000;
      w.forEach((x) => x.res());
      afterAuth();
    },
    error_callback: () => {
      const w = tokWaiters;
      tokWaiters = [];
      w.forEach((x) => x.rej(new Error("Sign-in was cancelled or blocked. Tap Connect, then Retry.")));
    },
  });
}

function signIn() {
  if (!getClientId()) {
    toast("Add your client ID in Settings first");
    showTab("settings");
    return Promise.reject(new Error("Add your client ID in Settings first."));
  }
  if (!tokenClient) initAuth();
  if (!tokenClient) {
    toast("Google sign-in is still loading. Try again.");
    return Promise.reject(new Error("Google sign-in is still loading."));
  }
  return new Promise((res, rej) => {
    tokWaiters.push({ res, rej });
    tokenClient.requestAccessToken({ prompt: token ? "" : "select_account" });
  });
}

async function ensureToken() {
  if (token && Date.now() < tokExp) return;
  await signIn();
}
$("#signBtn").onclick = $("#signBtn2").onclick = () => signIn().catch(() => {});
$("#outBtn").onclick = () => {
  if (token && window.google) google.accounts.oauth2.revoke(token, () => {});
  token = null;
  tokExp = 0;
  setAcct(null);
  toast("Logged out");
};
function setAcct(name) {
  const t = name ? "Connected as " + name : "Not connected to YouTube";
  $("#acct").textContent = t;
  $("#acct2").textContent = t;
  $("#signBtn").textContent = $("#signBtn2").textContent = name ? "Reconnect" : "Connect";
}

async function api(url, opt = {}) {
  await ensureToken();
  const r = await fetch(url, {
    ...opt,
    headers: { ...(opt.headers || {}), Authorization: "Bearer " + token },
  });
  if (r.status === 401) {
    token = null;
    setAcct(null);
    throw new Error("Your Google session expired. Tap Connect, then Retry.");
  }
  return r;
}

async function afterAuth() {
  try {
    const c = await (await api("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true")).json();
    if (!c.items || !c.items.length) {
      setAcct("Google account (no YouTube channel found)");
      toast("This account has no YouTube channel.");
      return;
    }
    setAcct(c.items[0].snippet.title);
    const p = await (await api("https://www.googleapis.com/youtube/v3/playlists?part=snippet&mine=true&maxResults=50")).json();
    const cur = $("#pl").value;
    $("#pl").innerHTML = '<option value="">None</option>' + (p.items || []).map((i) => `<option value="${i.id}">${esc(i.snippet.title)}</option>`).join("");
    $("#pl").value = cur;
  } catch (e) {
    toast(e.message);
  }
}

// ---------- Queue persistence (IndexedDB) ----------

function serializeItem(it) {
  return {
    id: it.id,
    fp: it.fp,
    name: it.file.name,
    size: it.file.size,
    lastModified: it.file.lastModified,
    mimeType: it.file.type,
    fileBlob: it.file,
    title: it.title,
    thumbBlob: it.thumb || null,
    thumbName: it.thumb ? it.thumb.name : null,
    thumbMimeType: it.thumb ? it.thumb.type : null,
    status: it.status,
    videoId: it.videoId || null,
    musicBlob: it.music || null,
    musicName: it.music ? it.music.name : null,
    musicMimeType: it.music ? it.music.type : null,
    musicVolume: it.musicVolume ?? 30,
    musicCandidates: it.musicCandidates || [],
  };
}

function deserializeItem(s) {
  const file = new File([s.fileBlob], s.name, { type: s.mimeType || "video/mp4", lastModified: s.lastModified || Date.now() });
  const thumb = s.thumbBlob
    ? new File([s.thumbBlob], s.thumbName || "thumb.jpg", { type: s.thumbMimeType || "image/jpeg" })
    : null;
  return {
    id: s.id,
    fp: s.fp,
    file,
    title: s.title || s.name,
    thumb,
    status: s.status === "active" ? "waiting" : s.status,
    videoId: s.videoId || null,
    offset: 0,
    session: null,
    music: s.musicBlob
      ? new File([s.musicBlob], s.musicName || "music.mp3", { type: s.musicMimeType || "audio/mpeg" })
      : null,
    musicVolume: s.musicVolume ?? 30,
    musicCandidates: s.musicCandidates || [],
  };
}

async function persistAdd(it) {
  try { await queueDB.add(serializeItem(it)); } catch (e) { console.warn("queueDB add failed:", e); }
}
async function persistUpdate(id, patch) {
  try {
    const db = await queueDB.getAll();
    const full = db.find((x) => x.id === id);
    if (!full) return;
    await queueDB.add({ ...full, ...patch });
  } catch (e) { console.warn("queueDB update failed:", e); }
}
async function persistRemove(id) {
  try { await queueDB.remove(id); } catch (e) { console.warn("queueDB remove failed:", e); }
}

// ---------- Queue UI ----------

const fp = (f) => f.name + "|" + f.size + "|" + (f.lastModified || 0);

function addFiles(files) {
  const errs = [];
  for (const f of files) {
    const okExt = /\.(mp4|mov|m4v|avi|wmv|flv|mkv|webm|mpg|mpeg|3gp|3gpp|ogv|ts)$/i.test(f.name);
    if (!(f.type || "").startsWith("video/") && !okExt) { errs.push(f.name + " isn\u2019t a supported video."); continue; }
    if (!f.size) { errs.push(f.name + " is empty."); continue; }
    if (queue.some((q) => q.fp === fp(f))) continue;

    const it = {
      id: ++uid,
      file: f,
      fp: fp(f),
      title: f.name.replace(/\.[^.]+$/, "").replace(/_+/g, " ").slice(0, 100),
      thumb: null,
      status: "waiting",
      offset: 0,
      session: null,
    };
    queue.push(it);
    renderItem(it);
    persistAdd(it);
  }
  $("#eVid").textContent = errs.join(" ");
  $("#vidFile").value = "";
  refresh();
}
$("#vidFile").onchange = (e) => addFiles([...e.target.files]);

function renderItem(it) {
  const d = document.createElement("div");
  d.className = "ud-panel ud-item";
  it.el = d;
  d.innerHTML = `
    <video playsinline controls preload="metadata"></video>
    <div class="ud-meta"><span>${esc(it.file.name)}</span><span>${fmtSize(it.file.size)}</span><span class="d"></span></div>
    <label class="ud-label">Title <small class="ct"></small></label>
    <input type="text" maxlength="100" class="ti" aria-label="Title">
    <div class="ud-err e1"></div>
    <div class="thw ud-hide">
      <img class="ud-thumbimg th" alt="Thumbnail preview">
      <div class="ud-meta"><span class="tn"></span></div>
    </div>
    <div class="ud-actions" style="margin-top:10px;">
      <label class="ud-btn sm" style="margin:0;cursor:pointer;">
        <span class="tl">Add thumbnail</span>
        <input type="file" accept="image/jpeg,image/png" class="ud-hide tf">
      </label>
      <button class="ud-btn sm trm ud-hide">Remove thumbnail</button>
      <button class="ud-btn sm rm">Remove video</button>
    </div>
    <div class="ud-err e2"></div>
    <div class="music-candidates-panel ud-hide" style="margin-top:10px;">
      <div style="font-weight:600;margin-bottom:6px;">🎵 Suggested music (pick one, or use your own below)</div>
      <div class="mc-list"></div>
    </div>
    <div class="music-row" style="margin-top:10px;">
      <div class="ud-actions">
        <label class="ud-btn sm" style="margin:0;cursor:pointer;">
          <span class="ml">🎵 Add background music</span>
          <input type="file" accept="audio/*" class="ud-hide mf">
        </label>
        <button class="ud-btn sm mrm ud-hide">Remove music</button>
      </div>
      <div class="music-info ud-hide" style="margin-top:8px;">
        <div class="ud-meta"><span class="mn"></span></div>
        <label class="ud-label" style="margin-top:6px;">Music volume <small class="mvol-label">30%</small></label>
        <input type="range" min="0" max="100" value="30" class="mvol" style="width:100%;">
      </div>
    </div>
    <div class="ud-err em"></div>
    <div class="sw ud-hide">
      <div class="ud-stats"><span class="ud-st st"></span><span class="sp"></span><span class="pb"></span></div>
      <div class="ud-bar"><i></i></div>
    </div>
    <div class="ud-err e3"></div>
    <div class="ud-actions" style="margin-top:10px;">
      <a class="ud-btn sm op ud-hide" target="_blank" rel="noopener" style="text-decoration:none;">Open on YouTube</a>
      <button class="ud-btn sm rt ud-hide">Retry</button>
    </div>`;

  const q = (s) => d.querySelector(s);
  const v = q("video");
  it.url = URL.createObjectURL(it.file);
  v.src = it.url;
  v.onloadedmetadata = () => { q(".d").textContent = fmtDur(v.duration); };

  // Hidden audio element — plays music in sync with video preview
  it.musicAudio = new Audio();
  it.musicAudio.preload = "auto";
  v.addEventListener("play", () => {
    if (it.music && it.musicUrl) {
      it.musicAudio.src = it.musicUrl;
      it.musicAudio.volume = (it.musicVolume ?? 30) / 100;
      it.musicAudio.loop = true;
      try {
        const mDur = it.musicAudio.duration || 1;
        it.musicAudio.currentTime = (v.currentTime || 0) % mDur;
      } catch (_) {}
      it.musicAudio.play().catch(() => {});
    }
  });
  v.addEventListener("pause", () => { try { it.musicAudio.pause(); } catch (_) {} });
  v.addEventListener("ended", () => { try { it.musicAudio.pause(); } catch (_) {} });
  v.addEventListener("seeked", () => {
    if (it.music && it.musicUrl && !it.musicAudio.paused) {
      try {
        const mDur = it.musicAudio.duration || 1;
        it.musicAudio.currentTime = (v.currentTime || 0) % mDur;
      } catch (_) {}
    }
  });

  const ti = q(".ti");
  ti.value = it.title;
  q(".ct").textContent = it.title.length + "/100";
  ti.oninput = () => {
    it.title = ti.value;
    q(".ct").textContent = ti.value.length + "/100";
    q(".e1").textContent = "";
    persistUpdate(it.id, { title: ti.value });
  };

  q(".tf").onchange = (e) => setThumb(it, e.target.files[0]);
  q(".trm").onclick = () => clearThumb(it);
  q(".mf").onchange = (e) => setMusic(it, e.target.files[0]);
  q(".mrm").onclick = () => clearMusic(it);
  q(".mvol").oninput = (e) => {
    it.musicVolume = parseInt(e.target.value, 10);
    q(".mvol-label").textContent = it.musicVolume + "%";
    if (it.musicAudio) it.musicAudio.volume = it.musicVolume / 100;
    persistUpdate(it.id, { musicVolume: it.musicVolume });
  };
  q(".rm").onclick = () => {
    URL.revokeObjectURL(it.url);
    if (it.thumbUrl) URL.revokeObjectURL(it.thumbUrl);
    if (it.musicUrl) URL.revokeObjectURL(it.musicUrl);
    if (it.musicAudio) { try { it.musicAudio.pause(); } catch (_) {} }
    queue = queue.filter((x) => x !== it);
    d.remove();
    persistRemove(it.id);
    refresh();
  };
  q(".rt").onclick = () => { if (busy) return; it.status = "waiting"; persistUpdate(it.id, { status: "waiting" }); run(); };

  $("#list").appendChild(d);

  if (it.thumb) restoreThumbVisual(it);
  if (it.music) restoreMusicVisual(it);

  // Render cloud music candidates if present
  const mcPanel = q(".music-candidates-panel");
  const mcList = q(".mc-list");
  if (it.musicCandidates && it.musicCandidates.length > 0 && mcPanel && mcList) {
    mcPanel.classList.remove("ud-hide");
    it._mcAudio = null;
    it._mcPlayingIdx = null;
    it.musicCandidates.forEach((mc, idx) => {
      const row = document.createElement("div");
      row.className = "mini-card";
      row.style.padding = ".5rem .75rem";
      row.style.marginBottom = ".4rem";
      const dur = mc.duration ? fmtDur(mc.duration) : "";
      row.innerHTML = `
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          <div style="flex:1;min-width:180px;">
            <div><strong>${esc(mc.title)}</strong> <span class="muted">— ${esc(mc.artist)}</span></div>
            <div class="muted" style="font-size:.8rem;">${esc(mc.license)}${dur ? " · " + dur : ""}${mc.source ? " · " + esc(mc.source) : ""}</div>
          </div>
          <button class="ud-btn sm mc-play" data-idx="${idx}">▶ Play</button>
          <button class="ud-btn sm mc-use" data-idx="${idx}">Use this</button>
        </div>`;
      row.querySelector(".mc-play").onclick = (ev) => {
        ev.stopPropagation();
        toggleMcPreview(it, idx, row);
      };
      row.querySelector(".mc-use").onclick = (ev) => {
        ev.stopPropagation();
        useCloudMusic(it, idx, row);
      };
      mcList.appendChild(row);
    });
  }
}

// ---------- Music candidate handlers ----------

function toggleMcPreview(it, idx, row) {
  const mc = it.musicCandidates[idx];
  if (!mc || !mc.url) return;

  if (it._mcAudio) {
    try { it._mcAudio.pause(); } catch (_) {}
    it._mcAudio = null;
  }
  if (it._mcPlayingIdx === idx) {
    it._mcPlayingIdx = null;
    row.querySelector(".mc-play").textContent = "▶ Play";
    return;
  }

  const audio = new Audio(mc.url);
  audio.volume = 0.7;
  audio.play().catch((err) => {
    toast("Could not preview: " + (err.message || err.name));
  });
  audio.onended = () => {
    row.querySelector(".mc-play").textContent = "▶ Play";
    if (it._mcPlayingIdx === idx) it._mcPlayingIdx = null;
  };
  it._mcAudio = audio;
  it._mcPlayingIdx = idx;
  row.querySelector(".mc-play").textContent = "■ Stop";
  it.el.querySelectorAll(".mc-play").forEach((btn) => {
    if (btn !== row.querySelector(".mc-play")) btn.textContent = "▶ Play";
  });
}

async function useCloudMusic(it, idx, row) {
  const mc = it.musicCandidates[idx];
  if (!mc || !mc.url) { toast("No URL for this track."); return; }

  const useBtn = row.querySelector(".mc-use");
  useBtn.disabled = true;
  useBtn.textContent = "Fetching…";

  if (it._mcAudio) { try { it._mcAudio.pause(); } catch (_) {} it._mcAudio = null; }
  it._mcPlayingIdx = null;
  it.el.querySelectorAll(".mc-play").forEach((btn) => { btn.textContent = "▶ Play"; });

  try {
    // Retry once on transient failures
    let res = null;
    let lastErr = null;
    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        res = await fetch(mc.url);
        if (res.ok) break;
        lastErr = new Error("HTTP " + res.status);
        if (res.status >= 400 && res.status < 500) break;
        if (attempt < 2) await new Promise((r) => setTimeout(r, 2000));
      } catch (e) {
        lastErr = e;
        console.error("Music fetch attempt " + attempt + " failed:", e);
        if (attempt < 2) await new Promise((r) => setTimeout(r, 2000));
      }
    }
    if (!res || !res.ok) throw lastErr || new Error("Fetch failed");
    const blob = await res.blob();
    const file = new File([blob], `${mc.title.replace(/[^a-z0-9]/gi, "_")}.mp3`, {
      type: "audio/mpeg",
      lastModified: Date.now(),
    });

    it.music = file;
    if (!it.musicVolume) it.musicVolume = 30;
    if (it.musicUrl) URL.revokeObjectURL(it.musicUrl);
    it.musicUrl = URL.createObjectURL(file);

    if (it.musicAudio) {
      it.musicAudio.src = it.musicUrl;
      it.musicAudio.volume = it.musicVolume / 100;
      it.musicAudio.loop = true;
      it.musicAudio.load();
    }

    restoreMusicVisual(it);

    const vEl = it.el.querySelector("video");
    if (vEl && !vEl.paused && it.musicAudio) {
      it.musicAudio.play().catch((err) => console.warn("music play failed:", err));
    }

    persistUpdate(it.id, {
      musicBlob: file,
      musicName: file.name,
      musicMimeType: "audio/mpeg",
      musicVolume: it.musicVolume,
    });

    useBtn.textContent = "✓ In use";
    toast("Music selected. Use the volume slider to adjust.");
  } catch (e) {
    useBtn.disabled = false;
    useBtn.textContent = "Use this";
    let msg = e.message || String(e);
    if (/failed to fetch/i.test(msg)) {
      msg += " — the signed URL might be expired. Click 'Publish to cloud' on the Video page (fast) to refresh.";
    }
    console.error("useCloudMusic failed:", e);
    toast("Failed: " + msg, 8000);
  }
}

function restoreThumbVisual(it) {
  if (!it.thumb) return;
  if (it.thumbUrl) URL.revokeObjectURL(it.thumbUrl);
  it.thumbUrl = URL.createObjectURL(it.thumb);
  const $i = (s) => it.el.querySelector(s);
  $i(".th").src = it.thumbUrl;
  $i(".thw").classList.remove("ud-hide");
  $i(".trm").classList.remove("ud-hide");
  $i(".tl").textContent = "Replace thumbnail";
  $i(".tn").textContent = it.thumb.name;
}

const $i = (it, s) => it.el.querySelector(s);

function setThumb(it, f) {
  $i(it, ".e2").textContent = "";
  if (!f) return;
  if (!/^image\/(jpeg|png)$/.test(f.type)) {
    $i(it, ".e2").textContent = "Thumbnails must be JPG or PNG.";
    return;
  }
  if (f.size > 2 * 1024 * 1024) {
    $i(it, ".e2").textContent = "Thumbnail is " + fmtSize(f.size) + ". YouTube allows up to 2 MB.";
    return;
  }
  const url = URL.createObjectURL(f);
  const img = new Image();
  img.onload = () => {
    if (img.width < 640) {
      $i(it, ".e2").textContent = "Thumbnail must be at least 640 pixels wide.";
      URL.revokeObjectURL(url);
      return;
    }
    if (it.thumbUrl) URL.revokeObjectURL(it.thumbUrl);
    it.thumb = f;
    it.thumbUrl = url;
    it.thumbDone = false;
    $i(it, ".th").src = url;
    $i(it, ".tn").textContent = f.name + " \u2022 " + img.width + "\u00d7" + img.height;
    $i(it, ".thw").classList.remove("ud-hide");
    $i(it, ".trm").classList.remove("ud-hide");
    $i(it, ".tl").textContent = "Replace thumbnail";
    persistUpdate(it.id, { thumbBlob: f, thumbName: f.name, thumbMimeType: f.type });
  };
  img.onerror = () => { $i(it, ".e2").textContent = "Couldn\u2019t read that image."; };
  img.src = url;
}

function clearThumb(it) {
  it.thumb = null;
  if (it.thumbUrl) URL.revokeObjectURL(it.thumbUrl);
  it.thumbUrl = null;
  $i(it, ".tf").value = "";
  $i(it, ".thw").classList.add("ud-hide");
  $i(it, ".trm").classList.add("ud-hide");
  $i(it, ".tl").textContent = "Add thumbnail";
  persistUpdate(it.id, { thumbBlob: null, thumbName: null, thumbMimeType: null });
}

function setMusic(it, f) {
  $i(it, ".em").textContent = "";
  if (!f) return;
  if (!/^audio\//.test(f.type) && !/\.(mp3|wav|m4a|aac|ogg|flac)$/i.test(f.name)) {
    $i(it, ".em").textContent = "Music must be an audio file (MP3, WAV, M4A, etc.).";
    return;
  }
  if (f.size > 100 * 1024 * 1024) {
    $i(it, ".em").textContent = "Music file is " + fmtSize(f.size) + ". Keep it under 100 MB.";
    return;
  }
  it.music = f;
  it.musicVolume = it.musicVolume ?? 30;
  if (it.musicUrl) URL.revokeObjectURL(it.musicUrl);
  it.musicUrl = URL.createObjectURL(f);
  restoreMusicVisual(it);
  // If the video is currently playing, start the music now
  const vEl = it.el && it.el.querySelector("video");
  if (vEl && !vEl.paused && it.musicAudio) {
    it.musicAudio.src = it.musicUrl;
    it.musicAudio.volume = it.musicVolume / 100;
    it.musicAudio.loop = true;
    it.musicAudio.play().catch(() => {});
  }
  persistUpdate(it.id, {
    musicBlob: f,
    musicName: f.name,
    musicMimeType: f.type || "audio/mpeg",
    musicVolume: it.musicVolume,
  });
}

function clearMusic(it) {
  it.music = null;
  if (it.musicUrl) {
    URL.revokeObjectURL(it.musicUrl);
    it.musicUrl = null;
  }
  if (it.musicAudio) {
    try { it.musicAudio.pause(); } catch (_) {}
    it.musicAudio.src = "";
  }
  $i(it, ".mf").value = "";
  $i(it, ".music-info").classList.add("ud-hide");
  $i(it, ".mrm").classList.add("ud-hide");
  $i(it, ".ml").textContent = "🎵 Add background music";
  persistUpdate(it.id, { musicBlob: null, musicName: null, musicMimeType: null });
}

function restoreMusicVisual(it) {
  if (!it.music) return;
  if (!it.musicUrl) it.musicUrl = URL.createObjectURL(it.music);
  const $i2 = (s) => it.el.querySelector(s);
  $i2(".mn").textContent = it.music.name + " \u2022 " + fmtSize(it.music.size);
  $i2(".mvol").value = it.musicVolume ?? 30;
  $i2(".mvol-label").textContent = (it.musicVolume ?? 30) + "%";
  $i2(".music-info").classList.remove("ud-hide");
  $i2(".mrm").classList.remove("ud-hide");
  $i2(".ml").textContent = "Replace background music";
}

function lock(on) {
  $("#vidPick").style.opacity = on ? ".5" : "";
  $("#vidPick").style.pointerEvents = on ? "none" : "";
  $("#clearDone").disabled = on;
  queue.forEach((it) => it.el.querySelectorAll(".ti,.tf,.rm,.trm").forEach((e) => (e.disabled = on)));
}

function refresh() {
  const waiting = queue.filter((q) => q.status === "waiting").length;
  const done = queue.filter((q) => q.status === "done").length;
  $("#goBtn").disabled = busy || !waiting;
  $("#goBtn").textContent = waiting ? `Upload ${waiting} video${waiting > 1 ? "s" : ""} to YouTube` : "Upload to YouTube";
  $("#sumPanel").classList.toggle("ud-hide", !queue.length);
  $("#sum").textContent = `${done} of ${queue.length} uploaded`;
  $("#clearDone").classList.toggle("ud-hide", !done);
}

$("#clearDone").onclick = () => {
  queue.filter((q) => q.status === "done").forEach((it) => {
    URL.revokeObjectURL(it.url);
    if (it.thumbUrl) URL.revokeObjectURL(it.thumbUrl);
    it.el.remove();
    persistRemove(it.id);
  });
  queue = queue.filter((q) => q.status !== "done");
  refresh();
};

// ---------- Shared details ----------

const FIELDS = ["desc", "tags", "cat", "priv", "lang", "rec", "lic", "pl"];
const counters = () => {
  $("#cDesc").textContent = $("#desc").value.length + "/5000";
  $("#cTags").textContent = $("#tags").value.length + "/500";
};
function saveDraft() {
  const d = {};
  FIELDS.filter((k) => k !== "pl").forEach((k) => (d[k] = $("#" + k).value));
  d.emb = $("#emb").checked;
  d.stats = $("#stats").checked;
  d.kids = document.querySelector("[name=kids]:checked").value;
  ls.set("draft2", JSON.stringify(d));
}
function loadDraft() {
  try {
    const d = JSON.parse(ls.get("draft2") || "{}");
    FIELDS.filter((k) => k !== "pl").forEach((k) => { if (d[k] != null) $("#" + k).value = d[k]; });
    if ("emb" in d) $("#emb").checked = d.emb;
    if ("stats" in d) $("#stats").checked = d.stats;
    if (d.kids) document.querySelector(`[name=kids][value=${d.kids}]`).checked = true;
  } catch (e) {}
  counters();
}

document.querySelectorAll("#p-upload .ud-panel :is(textarea,select,input[type=text],input[type=date],input[type=checkbox],input[type=radio])")
  .forEach((el) => {
    if (!el.closest("#list")) el.addEventListener("input", () => { counters(); saveDraft(); });
  });

$("#clearForm").onclick = () => {
  FIELDS.forEach((k) => {
    const e = $("#" + k);
    e.value = k === "cat" ? "22" : k === "priv" ? "private" : k === "lic" ? "youtube" : "";
  });
  $("#emb").checked = true;
  $("#stats").checked = true;
  document.querySelector("[name=kids][value=false]").checked = true;
  counters();
  saveDraft();
};
loadDraft();

const parseTags = () => $("#tags").value.split(",").map((t) => t.trim()).filter(Boolean);
const snapshot = () => ({
  desc: $("#desc").value,
  tags: parseTags(),
  cat: $("#cat").value,
  priv: $("#priv").value,
  kids: document.querySelector("[name=kids]:checked").value === "true",
  lang: $("#lang").value,
  rec: $("#rec").value,
  lic: $("#lic").value,
  emb: $("#emb").checked,
  stats: $("#stats").checked,
  pl: $("#pl").value,
});

// ---------- Upload engine ----------

function setSt(it, t, pct) {
  const s = it.el.querySelector(".sw");
  s.classList.remove("ud-hide");
  $i(it, ".st").textContent = t;
  if (pct != null) $i(it, ".ud-bar i").style.width = pct + "%";
}

function prog(it, done, total, t0, base) {
  const p = Math.min(100, (done / total) * 100);
  $i(it, ".ud-bar i").style.width = p + "%";
  $i(it, ".pb").textContent = p.toFixed(1) + "% \u2022 " + fmtSize(done) + " / " + fmtSize(total);
  const sec = (Date.now() - t0) / 1000;
  if (sec > 1 && done > base) $i(it, ".sp").textContent = fmtSize((done - base) / sec) + "/s";
}

function xhrPut(url, headers, body, onprog) {
  return new Promise((res, rej) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    for (const k in headers) x.setRequestHeader(k, headers[k]);
    if (onprog) x.upload.onprogress = (e) => onprog(e.loaded);
    x.onload = () => res(x);
    x.onerror = () => rej(new Error("network"));
    x.ontimeout = () => rej(new Error("network"));
    x.send(body);
  });
}

async function queryOffset(url, total) {
  const x = await xhrPut(url, { "Content-Range": `bytes */${total}` }, null);
  if (x.status === 200 || x.status === 201) return { done: true, x };
  if (x.status === 308) {
    const r = x.getResponseHeader("Range");
    return { offset: r ? parseInt(r.split("-")[1]) + 1 : 0 };
  }
  throw new Error("resume_failed_" + x.status);
}

function apiMsg(e, status) {
  const m = e && e.error && (e.error.message || "");
  const reason = e && e.error && e.error.errors && e.error.errors[0] && e.error.errors[0].reason;
  if (reason === "quotaExceeded" || reason === "dailyLimitExceeded")
    return "YouTube\u2019s daily API quota is used up. It resets at midnight Pacific Time.";
  if (reason === "uploadLimitExceeded") return "You\u2019ve reached YouTube\u2019s daily upload limit for this channel.";
  if (status === 403) return "YouTube refused this request. " + m;
  if (status === 401) return "Your Google session expired. Tap Connect, then Retry.";
  return m || "Request failed (" + status + ")";
}

async function uploadVideo(it, f) {
  const total = f.size, M = runMeta;
  const parts = ["snippet", "status"];
  const body = {
    snippet: { title: it.title.trim(), description: M.desc, tags: M.tags, categoryId: M.cat },
    status: { privacyStatus: M.priv, selfDeclaredMadeForKids: M.kids, license: M.lic, embeddable: M.emb, publicStatsViewable: M.stats },
  };
  if (M.lang) { body.snippet.defaultLanguage = M.lang; body.snippet.defaultAudioLanguage = M.lang; }
  if (M.rec) { body.recordingDetails = { recordingDate: M.rec + "T00:00:00Z" }; parts.push("recordingDetails"); }
  const r = await api(`https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=${parts.join(",")}`, {
    method: "POST",
    headers: { "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": total, "X-Upload-Content-Type": f.type || "video/*" },
    body: JSON.stringify(body),
  });
  if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(apiMsg(e, r.status)); }
  it.session = r.headers.get("Location");
  if (!it.session) throw new Error("YouTube didn\u2019t return an upload address.");

  setSt(it, "Uploading");
  const t0 = Date.now(), base = it.offset;
  let fails = 0;
  while (it.offset < total) {
    const start = it.offset, end = Math.min(start + CHUNK, total);
    try {
      await online();
      const x = await xhrPut(it.session, { "Content-Range": `bytes ${start}-${end - 1}/${total}` }, f.slice(start, end), (l) => prog(it, start + l, total, t0, base));
      if (x.status === 200 || x.status === 201) { it.offset = total; prog(it, total, total, t0, base); return JSON.parse(x.responseText); }
      if (x.status === 308) { const r = x.getResponseHeader("Range"); it.offset = r ? parseInt(r.split("-")[1]) + 1 : end; fails = 0; prog(it, it.offset, total, t0, base); continue; }
      if (x.status >= 500 || x.status === 429) throw new Error("network");
      let e = {}; try { e = JSON.parse(x.responseText); } catch (_) {}
      throw Object.assign(new Error(apiMsg(e, x.status)), { fatal: true });
    } catch (err) {
      if (err.fatal) throw err;
      if (++fails > 10) throw new Error("The connection kept failing. Tap Retry to resume where it stopped.");
      setSt(it, "Reconnecting\u2026");
      await sleep(Math.min(1000 * 2 ** fails, 20000));
      await online();
      try { const q = await queryOffset(it.session, total); if (q.done) return JSON.parse(q.x.responseText); it.offset = q.offset; } catch (e2) {}
      setSt(it, "Uploading");
    }
  }
}

async function process(it) {
  it.status = "active";
  it.el.classList.remove("failed");
  it.el.classList.add("active");
  $i(it, ".e3").textContent = "";
  $i(it, ".rt").classList.add("ud-hide");
  setSt(it, "Preparing");
  try {
    await ensureToken();
    let videoId = it.videoId;
    if (!videoId) {
      let uploadFile = it.file;
      let musicWarn = "";
      if (it.music) {
        setSt(it, "Mixing music (slow on mobile)…");
        try {
          uploadFile = await mixMusicWithVideo(it.file, it.music, it.musicVolume ?? 30, (msg) => {
            setSt(it, "Music: " + msg);
          });
        } catch (e) {
          musicWarn = "Music mixing failed: " + (e.message || e) + " ";
          uploadFile = it.file;
          console.warn("Music mixing failed:", e);
        }
      }
      setSt(it, "Preparing upload…");
      const v = await uploadVideo(it, uploadFile);
      videoId = v.id;
      it.videoId = videoId;
      if (musicWarn) $i(it, ".e3").textContent = musicWarn;
      persistUpdate(it.id, { videoId });
    }
    const op = $i(it, ".op");
    op.href = "https://www.youtube.com/watch?v=" + videoId;
    op.classList.remove("ud-hide");
    let warn = ""; it.thumbFailed = false;
    if (it.thumb && !it.thumbDone) {
      setSt(it, "Uploading thumbnail", 100);
      try {
        const r = await api(`https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId=${videoId}&uploadType=media`, {
          method: "POST",
          headers: { "Content-Type": it.thumb.type },
          body: it.thumb,
        });
        if (!r.ok) {
          const e = await r.json().catch(() => ({}));
          throw new Error(apiMsg(e, r.status) + (r.status === 403 ? " Custom thumbnails need a verified YouTube account (youtube.com/verify)." : ""));
        }
        it.thumbDone = true;
      } catch (e) { warn += "Thumbnail failed: " + e.message + " "; it.thumbFailed = true; }
    }
    if (runMeta.pl && !it.plDone) {
      setSt(it, "Adding to playlist", 100);
      try {
        const r = await api("https://www.googleapis.com/youtube/v3/playlistItems?part=snippet", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ snippet: { playlistId: runMeta.pl, resourceId: { kind: "youtube#video", videoId: videoId } } }),
        });
        if (!r.ok) throw new Error("could not add to playlist");
        it.plDone = true;
      } catch (e) { warn += "Playlist: " + e.message + ". "; }
    }
    it.status = "done";
    it.el.classList.remove("active");
    it.el.classList.add("done");
    setSt(it, "Uploaded", 100);
    $i(it, ".sp").textContent = "";
    $i(it, ".e3").textContent = warn;
    if (it.thumbFailed) { $i(it, ".rt").textContent = "Retry thumbnail"; $i(it, ".rt").classList.remove("ud-hide"); }
    persistUpdate(it.id, { status: "done", videoId });
    try {
      const L = JSON.parse(ls.get("done") || "[]");
      L.push(it.fp);
      ls.set("done", JSON.stringify(L.slice(-100)));
    } catch (e) {}
    watch(it);
  } catch (e) {
    it.status = "failed";
    it.el.classList.remove("active");
    it.el.classList.add("failed");
    setSt(it, "Stopped");
    $i(it, ".e3").textContent = e.message || "Something went wrong.";
    $i(it, ".rt").textContent = "Retry";
    $i(it, ".rt").classList.remove("ud-hide");
    persistUpdate(it.id, { status: "failed" });
  }
}

async function watch(it) {
  for (let i = 0; i < 20; i++) {
    await sleep(6000);
    try {
      const d = await (await api(`https://www.googleapis.com/youtube/v3/videos?part=status&id=${it.videoId}`)).json();
      const s = d.items && d.items[0] && d.items[0].status;
      if (!s) continue;
      if (s.uploadStatus === "processed") { $i(it, ".st").textContent = "Uploaded and processed"; return; }
      if (s.uploadStatus === "rejected" || s.uploadStatus === "failed") {
        $i(it, ".st").textContent = "YouTube rejected this video";
        $i(it, ".e3").textContent = "Reason: " + (s.rejectionReason || s.failureReason || s.uploadStatus);
        return;
      }
    } catch (e) { return; }
  }
}

async function run() {
  if (busy) return;
  busy = true;
  runMeta = snapshot();
  lock(true);
  refresh();
  try { wake = await navigator.wakeLock.request("screen"); } catch (e) {}
  let it;
  while ((it = queue.find((q) => q.status === "waiting"))) await process(it);
  busy = false;
  lock(false);
  refresh();
  try { wake && wake.release(); } catch (e) {}
  const bad = queue.filter((q) => q.status === "failed").length;
  toast(bad ? `${bad} upload${bad > 1 ? "s" : ""} stopped. Tap Retry on each.` : "All uploads finished.", 6000);
}

$("#goBtn").onclick = async () => {
  if (busy) return;
  const waiting = queue.filter((q) => q.status === "waiting");
  let ok = true;
  queue.forEach((q) => $i(q, ".e1").textContent = "");
  waiting.forEach((q) => {
    if (!q.title.trim()) { $i(q, ".e1").textContent = "Enter a title."; ok = false; }
    else if (/[<>]/.test(q.title)) { $i(q, ".e1").textContent = "Titles can\u2019t contain < or >."; ok = false; }
  });
  $("#eTags").textContent = "";
  if (/[<>]/.test($("#desc").value + $("#tags").value)) { $("#eTags").textContent = "Description and tags can\u2019t contain < or >."; ok = false; }
  if (parseTags().join(",").length > 500) { $("#eTags").textContent = "Tags are over 500 characters."; ok = false; }
  if (!ok) { const e = document.querySelector(".ud-err:not(:empty)"); if (e) e.scrollIntoView({ behavior: "smooth", block: "center" }); return; }
  try { await ensureToken(); } catch (e) { return; }
  try {
    const L = JSON.parse(ls.get("done") || "[]");
    const dup = waiting.filter((q) => L.includes(q.fp));
    if (dup.length && !confirm(dup.length + " of these files were already uploaded from this browser. Upload them again?")) return;
  } catch (e) {}
  run();
};

addEventListener("beforeunload", (e) => { if (busy) { e.preventDefault(); e.returnValue = ""; } });

// ---------- "Load from cloud" (manifest + B2) ----------

// ---------- Hidden cloud videos (stored locally per browser) ----------

let showHiddenCloud = false;

function getHiddenCloudIds() {
  try { return JSON.parse(ls.get("cloud_hidden") || "[]"); } catch (e) { return []; }
}
function setHiddenCloudIds(ids) {
  ls.set("cloud_hidden", JSON.stringify(ids));
}
function hideCloudVideo(pid) {
  const ids = getHiddenCloudIds();
  if (!ids.includes(pid)) ids.push(pid);
  setHiddenCloudIds(ids);
}
function unhideCloudVideo(pid) {
  setHiddenCloudIds(getHiddenCloudIds().filter((x) => x !== pid));
}

async function loadCloudList() {
  $("#cloudMsg").textContent = "Loading manifest…";
  $("#cloudList").innerHTML = "";
  try {
    const res = await fetch(MANIFEST_URL + "?t=" + Date.now(), { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const manifest = await res.json();
    if (!manifest.videos || manifest.videos.length === 0) {
      $("#cloudMsg").textContent = "No videos in manifest yet. Process a project through Video export in the Studio, then run manifest refresh.";
      return;
    }

    const hidden = getHiddenCloudIds();
    const hiddenCount = manifest.videos.filter((v) => hidden.includes(v.project_id)).length;
    const visibleCount = manifest.videos.length - hiddenCount;

    $("#cloudMsg").textContent = `${visibleCount} video(s) available (manifest built ${new Date(manifest.generated_at).toLocaleString()}).`;

    if (hiddenCount > 0) {
      const toggleBtn = document.createElement("button");
      toggleBtn.className = "ud-btn sm";
      toggleBtn.style.marginBottom = "8px";
      toggleBtn.textContent = showHiddenCloud
        ? `Hide ${hiddenCount} hidden video(s)`
        : `Show ${hiddenCount} hidden video(s)`;
      toggleBtn.onclick = () => {
        showHiddenCloud = !showHiddenCloud;
        loadCloudList();
      };
      $("#cloudList").appendChild(toggleBtn);
    }

    const visible = manifest.videos.filter((v) => !hidden.includes(v.project_id) || showHiddenCloud);

    visible.forEach((v) => {
      const isHidden = hidden.includes(v.project_id);
      const div = document.createElement("div");
      div.className = "ud-cloud-vid";
      if (isHidden) div.style.opacity = "0.55";
      const size = v.file_size_bytes ? fmtSize(v.file_size_bytes) : "";
      const dur = v.duration_seconds ? fmtDur(v.duration_seconds) : "";
      div.innerHTML = `
        <div class="ud-cloud-info">
          <div class="ud-cloud-title">${esc(v.title)}${isHidden ? " <span style='color:#94a3b8;font-weight:400;font-size:.85rem;'>(hidden)</span>" : ""}</div>
          <div class="ud-cloud-meta">#${v.project_id} · ${esc(v.movie_title)}${size ? " · " + size : ""}${dur ? " · " + dur : ""}</div>
        </div>
        <div class="ud-actions" style="gap:6px;">
          <button class="ud-btn sm add-btn" data-pid="${v.project_id}">Add to queue</button>
          ${isHidden
            ? `<button class="ud-btn sm restore-btn" data-pid="${v.project_id}">Restore</button>`
            : `<button class="ud-btn sm remove-btn" data-pid="${v.project_id}">Remove</button>`}
        </div>`;
      div.querySelector(".add-btn").onclick = () => addFromCloud(v, div);
      const removeBtn = div.querySelector(".remove-btn");
      if (removeBtn) {
        removeBtn.onclick = () => {
          const msg = `Remove "${v.title}" from this list?\n\nThe video file will stay in cloud storage, but won't appear here anymore.\n\nYou can bring it back later using the "Show hidden" button.`;
          const ok = confirm(msg);
          if (!ok) return;
          hideCloudVideo(v.project_id);
          toast("Removed from list. Use 'Show hidden' to restore.");
          loadCloudList();
        };
      }
      const restoreBtn = div.querySelector(".restore-btn");
      if (restoreBtn) {
        restoreBtn.onclick = () => {
          unhideCloudVideo(v.project_id);
          toast("Restored to list.");
          loadCloudList();
        };
      }
      $("#cloudList").appendChild(div);
    });
  } catch (e) {
    $("#cloudMsg").textContent = "Could not load manifest: " + e.message;
  }
}

async function addFromCloud(v, row) {
  const btn = row.querySelector(".add-btn");
  btn.disabled = true;
  btn.textContent = "Fetching…";
  try {
    if (!v.video_url) throw new Error("Signed URL missing or expired. Click Refresh list.");
    const res = await fetch(v.video_url);
    if (!res.ok) throw new Error("HTTP " + res.status + " from cloud storage");
    const blob = await res.blob();
    const file = new File([blob], `project-${v.project_id}-${v.movie_title.replace(/[^a-z0-9]/gi, "_")}.mp4`, { type: "video/mp4", lastModified: Date.now() });

    if (queue.some((q) => q.fp === fp(file))) {
      btn.textContent = "Already in queue";
      toast("This video is already in the queue.");
      return;
    }

    const it = {
      id: ++uid,
      file,
      fp: fp(file),
      title: (v.title || file.name).slice(0, 100),
      thumb: null,
      status: "waiting",
      offset: 0,
      session: null,
      musicCandidates: Array.isArray(v.music_candidates) ? v.music_candidates : [],
    };
    queue.push(it);
    renderItem(it);
    persistAdd(it);
    refresh();

    if (v.description && (!$("#desc").value.trim() || confirm("Replace the current description with the one from the manifest?"))) {
      $("#desc").value = v.description;
      counters();
      saveDraft();
    }

    btn.textContent = "Added ✓";
    toast("Added to queue. Ready to upload.");
  } catch (e) {
    btn.disabled = false;
    btn.textContent = "Add to queue";
    toast("Failed: " + e.message);
  }
}

$("#cloudLoadBtn").onclick = loadCloudList;

// ---------- Restore persisted queue on page load ----------

async function restoreQueue() {
  try {
    const stored = await queueDB.getAll();
    if (!stored.length) return;
    const sorted = stored.slice().sort((a, b) => a.id - b.id);
    for (const s of sorted) {
      if (queue.some((q) => q.id === s.id)) continue;
      const it = deserializeItem(s);
      if (it.id >= uid) uid = it.id;
      queue.push(it);
      renderItem(it);
    }
    if (queue.length) toast(`Restored ${queue.length} queued video(s) from last session.`, 3000);
    refresh();
  } catch (e) {
    console.warn("restoreQueue failed:", e);
  }
}

// ---------- Init ----------

(async function init() {
  if (window._gsi || (window.google && google.accounts)) initAuth();
  refresh();
  await restoreQueue();
  loadCloudList();
  if (!getClientId()) {
    setTimeout(() => toast("Welcome. Open Settings to add your Google client ID.", 6000), 600);
  }
})();
