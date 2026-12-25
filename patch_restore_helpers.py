from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

if "_script_has_section_timing" in s:
    print("already has _script_has_section_timing — check if it's defined")
    # Check if actually defined (not just referenced)
    if "def _script_has_section_timing(" in s:
        print("function definition present — no fix needed")
        raise SystemExit(0)

# Insert both functions right BEFORE `def _rebuild_manifest`
anchor = "def _rebuild_manifest(db: Session) -> dict:"

helpers = '''def _script_has_section_timing(script_data: dict) -> bool:
    """Return True if the script has per-section timing info (B1-exact mode)."""
    sections = script_data.get("sections") or []
    return any((s.get("target_duration_seconds") or 0) > 0 for s in sections)


def _concat_sections_to_mp3(section_results: list, output_path: Path):
    """Concatenate section MP3s into one file for preview (no padding)."""
    if not section_results:
        return
    if len(section_results) == 1:
        import shutil
        shutil.copy(section_results[0]["path"], str(output_path))
        return

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for sec in section_results:
        cmd += ["-i", sec["path"]]
    inputs = "".join(f"[{i}:a]" for i in range(len(section_results)))
    filter_str = f"{inputs}concat=n={len(section_results)}:v=0:a=1[out]"
    cmd += ["-filter_complex", filter_str, "-map", "[out]", str(output_path)]

    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg concat failed: {r.stderr[-500:]}")


'''

if anchor not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(anchor, helpers + anchor, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: _script_has_section_timing + _concat_sections_to_mp3 restored")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
