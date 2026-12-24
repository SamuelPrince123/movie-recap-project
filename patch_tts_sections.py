from pathlib import Path

p = Path("backend/app/tts.py")
s = p.read_text(encoding="utf-8")

# ---- 1. Add ffprobe helper right after imports ----
old_imports_end = '''import edge_tts

# Module-level cache for voices (avoid hitting the network on every request)'''

new_imports_end = '''import edge_tts
import subprocess

# Module-level cache for voices (avoid hitting the network on every request)'''

if old_imports_end not in s:
    print("!! imports block not found")
    raise SystemExit(1)
s = s.replace(old_imports_end, new_imports_end, 1)
print("1/4 subprocess import added")

# ---- 2. Add ffprobe_duration helper before get_voices_cached ----
ffprobe_helper = '''def _ffprobe_duration(path) -> float:
    """Return media duration in seconds using ffprobe."""
    r = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def get_voices_cached(lang_prefix: str = "en"):'''

anchor = 'def get_voices_cached(lang_prefix: str = "en"):'
if anchor not in s:
    print("!! get_voices_cached anchor not found")
    raise SystemExit(1)
s = s.replace(anchor, ffprobe_helper, 1)
print("2/4 ffprobe_duration helper added")

# ---- 3. Append generate_sections_audio function at end of file ----
sections_fn = '''


def generate_sections_audio(sections: list, voice: str, rate: str, pitch: str, output_dir) -> list:
    """Generate one MP3 per section (B1-exact mode).

    Args:
        sections: list of dicts with keys: order, heading, narration,
                  target_start_seconds, target_duration_seconds, approx_duration_seconds
        voice, rate, pitch: Edge TTS parameters
        output_dir: directory where section MP3s will be saved (Path or str)

    Returns:
        list of dicts (one per section) with:
        {order, filename, path, target_start_seconds, target_duration_seconds,
         actual_duration_seconds, text_length, heading}
    """
    from pathlib import Path as _Path

    out_dir = _Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for sec in sorted(sections, key=lambda x: int(x.get("order", 0) or 0)):
        order = int(sec.get("order", 0) or 0)
        narration = (sec.get("narration") or "").strip()
        if not narration:
            continue

        target_start = int(sec.get("target_start_seconds", 0) or 0)
        target_dur = int(sec.get("target_duration_seconds", 0) or 0)
        if target_dur <= 0:
            # fallback if timing fields missing
            target_dur = int(sec.get("approx_duration_seconds", 0) or 0)

        section_path = out_dir / f"section_{order}.mp3"

        try:
            asyncio.run(_generate_async(narration, voice, rate, pitch, str(section_path)))
        except Exception as e:
            raise RuntimeError(f"TTS failed on section {order}: {e}")

        if not section_path.exists() or section_path.stat().st_size == 0:
            raise RuntimeError(f"TTS produced no audio for section {order}")

        try:
            actual_dur = _ffprobe_duration(section_path)
        except Exception as e:
            raise RuntimeError(f"Could not measure section {order} audio: {e}")

        results.append({
            "order": order,
            "filename": section_path.name,
            "path": str(section_path),
            "target_start_seconds": target_start,
            "target_duration_seconds": target_dur,
            "actual_duration_seconds": round(actual_dur, 3),
            "text_length": len(narration),
            "heading": sec.get("heading", ""),
        })

    if not results:
        raise RuntimeError("No sections had narratable text.")

    return results'''

s = s.rstrip() + sections_fn + "\n"
print("3/4 generate_sections_audio function appended")

p.write_text(s, encoding="utf-8")
print("4/4 tts.py saved")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: tts.py has generate_sections_audio, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
