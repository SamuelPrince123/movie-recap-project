from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")
changes = 0

# ---- 1. Restore _ffprobe_duration ----
if "def _ffprobe_duration(" in s:
    print("1/3 _ffprobe_duration already present")
else:
    anchor = "def _script_has_section_timing(script_data: dict) -> bool:"
    if anchor not in s:
        print("!! 1/3 anchor _script_has_section_timing not found")
        raise SystemExit(1)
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


''' + anchor
    s = s.replace(anchor, helper, 1)
    changes += 1
    print("1/3 _ffprobe_duration restored")

# ---- 2. Install auto-adjust loop BEFORE `if isinstance(script, dict):\n        script["mode"] = mode` ----
old_anchor = '''    if isinstance(script, dict):
        script["mode"] = mode'''

if old_anchor not in s:
    print("!! 2/3 script[mode] anchor not found")
    # Try alternative
    alt = 'script["mode"] = mode'
    if alt in s:
        print("   found 'script[\"mode\"] = mode' but block differs — aborting")
    raise SystemExit(1)

new_block = '''    # Auto-adjust loop for target_words (clip_synced only)
    if mode == "clip_synced" and isinstance(script, dict) and target_words and clip_duration and clip_duration > 0:
        actual_words = len((script.get("full_script") or "").split())
        attempt_num = 1
        attempts_log = [{
            "attempt": 1,
            "wpm": round(wpm, 3),
            "actual_words": actual_words,
            "target_words": target_words,
        }]
        print(f"[script] attempt 1: wpm={wpm:.2f} \\u2192 {actual_words} words (target: {target_words})", flush=True)

        while attempt_num < 3:
            diff_pct = abs(actual_words - target_words) / target_words * 100
            if diff_pct <= 10:
                print(f"[script] word count within 10% ({diff_pct:.1f}% off)", flush=True)
                break

            if actual_words <= 0:
                break

            new_wpm = wpm * (target_words / actual_words)
            new_wpm = max(1.5, min(5.0, new_wpm))
            print(f"[script] adjusting wpm: {wpm:.2f} \\u2192 {new_wpm:.2f} (off by {diff_pct:.1f}%)", flush=True)
            wpm = new_wpm
            attempt_num += 1

            try:
                script = generate_script(
                    storyline,
                    analysis=analysis,
                    mode="clip_synced",
                    clip_duration=clip_duration,
                    wpm=wpm,
                )
                script, validation = validate_and_fix_script(script, max_retries=1, wpm=wpm)
                script["validation"] = validation
            except Exception as e:
                print(f"[script] retry attempt {attempt_num} failed: {e}", flush=True)
                break

            actual_words = len((script.get("full_script") or "").split())
            attempts_log.append({
                "attempt": attempt_num,
                "wpm": round(wpm, 3),
                "actual_words": actual_words,
                "target_words": target_words,
            })
            print(f"[script] attempt {attempt_num}: wpm={wpm:.2f} \\u2192 {actual_words} words (target: {target_words})", flush=True)

        script["total_words"] = actual_words
        script["target_words"] = target_words
        script["word_count_attempts"] = attempts_log
        script["word_count_matched"] = abs(actual_words - target_words) / target_words <= 0.10

    if isinstance(script, dict):
        script["mode"] = mode'''

s = s.replace(old_anchor, new_block, 1)
changes += 1
print("2/3 auto-adjust loop installed")

# ---- 3. Also: make ffprobe compute wpm work reliably ----
# After _ffprobe_duration is back, the existing code will compute wpm from target_words.
# No additional change needed — the earlier patch's "wpm computed from target_words + clip_duration"
# block should now succeed.

p.write_text(s, encoding="utf-8")
print(f"\nTotal changes: {changes}")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("3/3 Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)

print("\nSUCCESS: _ffprobe_duration restored + auto-adjust loop installed")
