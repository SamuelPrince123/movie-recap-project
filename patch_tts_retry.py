from pathlib import Path

p = Path("frontend/js/tts.js")
s = p.read_text(encoding="utf-8")

old = '''  try {
    const res = await window.api.generateTTS(currentProjectId, voice, rate, pitch);
    generateMsg.textContent = `✅ Narration generated.`;
    showResult(res.tts, currentProjectId);
  } catch (e) {
    generateMsg.textContent = `❌ ${e.message}`;
  } finally {
    generateBtn.disabled = false;
  }'''

new = '''  try {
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
  }'''

if old not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: TTS generate button now retries once on transient failures")
