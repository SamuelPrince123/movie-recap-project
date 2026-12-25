from pathlib import Path

p = Path("frontend/js/youtube.js")
s = p.read_text(encoding="utf-8")

old = '''  try {
    const res = await fetch(mc.url);
    if (!res.ok) throw new Error("HTTP " + res.status);
    const blob = await res.blob();
    const file = new File([blob], `${mc.title.replace(/[^a-z0-9]/gi, "_")}.mp3`, {
      type: "audio/mpeg",
      lastModified: Date.now(),
    });'''

new = '''  try {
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
    });'''

if old not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(old, new, 1)

old2 = '''  } catch (e) {
    useBtn.disabled = false;
    useBtn.textContent = "Use this";
    toast("Failed: " + (e.message || e));
  }
}'''

new2 = '''  } catch (e) {
    useBtn.disabled = false;
    useBtn.textContent = "Use this";
    let msg = e.message || String(e);
    if (/failed to fetch/i.test(msg)) {
      msg += " — the signed URL might be expired. Click 'Publish to cloud' on the Video page (fast) to refresh.";
    }
    console.error("useCloudMusic failed:", e);
    toast("Failed: " + msg, 8000);
  }
}'''

if old2 not in s:
    print("!! catch block not found")
    raise SystemExit(1)

s = s.replace(old2, new2, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: music fetch retry + better error message")
