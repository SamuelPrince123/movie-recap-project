from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

# 1. Add ffprobe helper near the other helpers (right after _script_has_section_timing)
anchor = '''def _script_has_section_timing(script_data: dict) -> bool:'''

helper = '''def _ffprobe_duration(path) -> float:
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


def _script_has_section_timing(script_data: dict) -> bool:'''

if anchor not in s:
    print("!! anchor for _script_has_section_timing not found")
    raise SystemExit(1)
s = s.replace(anchor, helper, 1)
print("1/3 _ffprobe_duration helper added to main.py")

# 2. Find the script_project endpoint — add clip duration measurement + pass through
old_call_block = '''    try:
        if mode == "clip_synced":
            script = generate_script(storyline, analysis=analysis, mode="clip_synced")
        else:
            script = generate_script(storyline, mode="full_movie")'''

new_call_block = '''    # Measure the real clip duration with ffprobe (authoritative — analysis
    # timestamps can be wrong, ffprobe is not)
    clip_duration = None
    try:
        uploads_dir = Path(__file__).resolve().parent.parent / "uploads" / f"project_{project_id}"
        for ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            candidate = uploads_dir / f"original{ext}"
            if candidate.exists():
                clip_duration = _ffprobe_duration(candidate)
                print(f"[script] ffprobe clip duration: {clip_duration:.2f}s", flush=True)
                break
    except Exception as e:
        print(f"[script] ffprobe failed: {e} — falling back to analysis-based duration", flush=True)
        clip_duration = None

    try:
        if mode == "clip_synced":
            script = generate_script(
                storyline,
                analysis=analysis,
                mode="clip_synced",
                clip_duration=clip_duration,
            )
        else:
            script = generate_script(storyline, mode="full_movie")'''

if old_call_block not in s:
    print("!! generate_script call block not found")
    print("   -- searching for alternative --")
    # Try a looser match
    import re
    m = re.search(r'    try:\n        if mode == "clip_synced":\n            script = generate_script\([^\n]*\n        else:\n            script = generate_script\([^\n]*', s)
    if m:
        s = s[:m.start()] + new_call_block + s[m.end():]
        print("   found via regex, replaced")
    else:
        print("!! could not find the try/if/else block — paste the surrounding lines")
        raise SystemExit(1)
else:
    s = s.replace(old_call_block, new_call_block, 1)
    print("2/3 script_project now measures clip duration + passes to generate_script")

p.write_text(s, encoding="utf-8")
print("3/3 main.py saved")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: main.py passes clip_duration to generate_script, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
