// Storage page logic — reads bucket usage from backend, handles cleanup buttons

const banner = document.getElementById("status-banner");
const usageSummary = document.getElementById("usage-summary");
const usageFill = document.getElementById("usage-fill");
const usageDetail = document.getElementById("usage-detail");
const filesBody = document.getElementById("files-body");
const cleanupMsg = document.getElementById("cleanup-msg");

function humanSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function humanDate(iso) {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    return d.toLocaleString();
  } catch (e) {
    return iso;
  }
}

function renderSummary(data) {
  usageSummary.textContent =
    `${humanSize(data.used_bytes)} used of ${humanSize(data.free_limit_bytes)} free tier — ` +
    `${data.percent_used.toFixed(2)}% used (${data.file_count} files)`;

  const pct = Math.min(100, data.percent_used);
  usageFill.style.width = `${pct}%`;

  // Color-code the bar
  if (pct >= 90) {
    usageFill.style.background = "#ef4444"; // red
  } else if (pct >= 70) {
    usageFill.style.background = "#f59e0b"; // amber
  } else {
    usageFill.style.background = "#3b82f6"; // blue
  }

  usageDetail.textContent = `${humanSize(data.remaining_bytes)} remaining before the free tier limit.`;

  // Fill files table
  filesBody.innerHTML = "";
  if (!data.files || data.files.length === 0) {
    filesBody.innerHTML = '<tr><td colspan="3" class="muted">Bucket is empty.</td></tr>';
    return;
  }
  data.files.forEach((f) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td style="font-family: monospace; font-size: .85rem;">${f.key}</td>
      <td>${humanSize(f.size)}</td>
      <td class="muted">${humanDate(f.last_modified)}</td>
    `;
    filesBody.appendChild(tr);
  });
}

async function loadSummary() {
  try {
    const data = await window.api.storageSummary();
    banner.textContent = "✅ Storage status loaded.";
    banner.className = "banner banner-ok";
    renderSummary(data);
  } catch (e) {
    banner.textContent = `⚠️ ${e.message}`;
    banner.className = "banner banner-error";
  }
}

async function runCleanup(payload) {
  if (!confirm(
    "This will permanently delete the oldest video file(s) from the bucket.\n\n" +
    "The manifest will be refreshed automatically.\n\n" +
    "Continue?"
  )) return;

  cleanupMsg.textContent = "Deleting… please wait.";
  cleanupMsg.style.color = "";

  try {
    const res = await window.api.storageCleanup(payload);
    cleanupMsg.textContent =
      `✅ Deleted ${res.deleted_count} file(s). ` +
      `Manifest now has ${res.manifest_count_after} video(s).`;
    cleanupMsg.style.color = "#4cd6a0";
    loadSummary(); // Refresh the list
  } catch (e) {
    cleanupMsg.textContent = `❌ ${e.message}`;
    cleanupMsg.style.color = "#ff7b7b";
  }
}

document.getElementById("cleanup-1").addEventListener("click", () => runCleanup({ delete_count: 1 }));
document.getElementById("cleanup-3").addEventListener("click", () => runCleanup({ delete_count: 3 }));
document.getElementById("cleanup-half").addEventListener("click", () => {
  // Ask backend to compute — half = delete oldest half via keep_newest
  // First, read current file count from the summary
  const rows = filesBody.querySelectorAll("tr").length;
  const keep = Math.max(1, Math.floor(rows / 2));
  runCleanup({ keep_newest: keep });
});

loadSummary();
