from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

start_marker = "    # Auto-adjust loop for target_words (clip_synced only)"
end_marker = '        script["word_count_matched"] = abs(actual_words - target_words) <= 10'

start_idx = s.find(start_marker)
end_idx = s.find(end_marker)

if start_idx == -1:
    print("!! start_marker NOT FOUND")
    alt = "Auto-adjust loop"
    if alt in s:
        idx = s.find(alt)
        print(f"   found 'Auto-adjust loop' at {idx}")
        print("   context:", repr(s[idx:idx+250]))
    raise SystemExit(1)

if end_idx == -1:
    print("!! end_marker NOT FOUND")
    alt = "word_count_matched"
    if alt in s:
        idx = s.find(alt)
        print(f"   found 'word_count_matched' at {idx}")
        print("   context:", repr(s[max(0,idx-100):idx+200]))
    raise SystemExit(1)

end_full = end_idx + len(end_marker)
if end_full < len(s) and s[end_full] == '\n':
    end_full += 1

new_loop = '''    # Auto-adjust loop v2: working_target based, best-tracking, capped step
    if mode == "clip_synced" and isinstance(script, dict) and target_words and clip_duration and clip_duration > 0:
        actual_words = len((script.get("full_script") or "").split())
        attempt_num = 1

        best_script = script
        best_word_count = actual_words
        best_working_target = working_target
        best_wpm = wpm
        best_diff = abs(actual_words - target_words)

        attempts_log = [{
            "attempt": 1,
            "working_target": round(working_target, 1),
            "wpm": round(wpm, 3),
            "actual_words": actual_words,
            "target_words": target_words,
            "diff": best_diff,
        }]
        print(f"[script] attempt 1: working={int(working_target)} (wpm={wpm:.2f}) -> {actual_words} words (desired: {int(target_words)}, off by {best_diff})", flush=True)

        while attempt_num < 5:
            if best_diff <= 10:
                print(f"[script] OK: word count within +-10 words ({best_diff} words off)", flush=True)
                break

            if actual_words <= 0:
                break

            new_working_target = working_target * (target_words / actual_words)
            new_working_target = max(100, min(2000, new_working_target))
            max_step = working_target * 0.15
            if new_working_target > working_target + max_step:
                new_working_target = working_target + max_step
            elif new_working_target < working_target - max_step:
                new_working_target = working_target - max_step
            new_working_target = int(round(new_working_target))

            new_wpm = new_working_target / clip_duration
            new_wpm = max(1.5, min(5.0, new_wpm))

            print(f"[script] adjusting working_target: {int(working_target)} -> {new_working_target} (was {abs(actual_words - int(target_words))} words off, new wpm={new_wpm:.2f})", flush=True)
            working_target = new_working_target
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
            new_diff = abs(actual_words - target_words)

            attempts_log.append({
                "attempt": attempt_num,
                "working_target": round(working_target, 1),
                "wpm": round(wpm, 3),
                "actual_words": actual_words,
                "target_words": target_words,
                "diff": new_diff,
            })

            if new_diff < best_diff:
                best_script = script
                best_word_count = actual_words
                best_working_target = working_target
                best_wpm = wpm
                best_diff = new_diff
                print(f"[script] attempt {attempt_num}: working={int(working_target)} (wpm={wpm:.2f}) -> {actual_words} words << NEW BEST (off by {new_diff})", flush=True)
            else:
                print(f"[script] attempt {attempt_num}: working={int(working_target)} (wpm={wpm:.2f}) -> {actual_words} words (off by {new_diff}, worse than best {best_word_count})", flush=True)

        script = best_script
        actual_words = best_word_count
        working_target = best_working_target
        wpm = best_wpm

        script["total_words"] = actual_words
        script["target_words"] = target_words
        script["working_target_final"] = round(working_target, 1)
        script["word_count_attempts"] = attempts_log
        script["word_count_matched"] = best_diff <= 10

        if best_diff > 10:
            print(f"[script] NOTE: best was {actual_words} words (off by {best_diff}), tolerance is +-10. Returning best attempt.", flush=True)
        else:
            print(f"[script] SUCCESS: {actual_words} words (off by {best_diff}, within +-10)", flush=True)
'''

s = s[:start_idx] + new_loop + s[end_full:]
p.write_text(s, encoding="utf-8")
print("SUCCESS: loop replaced with best-tracking + capped adjustment")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
