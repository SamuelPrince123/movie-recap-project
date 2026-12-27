from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

start_marker = "    # Auto-adjust loop v2: working_target based, best-tracking, capped step"
end_marker = '    if isinstance(script, dict):\n        script["mode"] = mode'

start_idx = s.find(start_marker)
if start_idx == -1:
    print("!! start_marker NOT FOUND (v2 loop header)")
    alt = "Auto-adjust loop"
    if alt in s:
        idx = s.find(alt)
        print("   found:", repr(s[idx:idx+200]))
    raise SystemExit(1)

end_idx = s.find(end_marker, start_idx)
if end_idx == -1:
    print("!! end_marker NOT FOUND (script[mode] line)")
    idx = s.find('script["mode"] = mode', start_idx)
    if idx != -1:
        print("   found near:", repr(s[idx-100:idx+60]))
    raise SystemExit(1)

new_code = '''    # Auto-adjust loop v3: up to 2 full runs, each up to 5 attempts
    if mode == "clip_synced" and isinstance(script, dict) and target_words and clip_duration and clip_duration > 0:
        actual_words = len((script.get("full_script") or "").split())
        initial_working = working_target
        initial_wpm = wpm

        g_best_script = script
        g_best_words = actual_words
        g_best_diff = abs(actual_words - target_words)
        g_best_working = working_target
        g_best_wpm = wpm
        g_attempts = []

        MAX_RUNS = 2
        MAX_ATTEMPTS_PER_RUN = 5

        for run_num in range(1, MAX_RUNS + 1):
            if run_num > 1:
                if g_best_diff <= 10:
                    break
                print(f"[script] === FULL RERUN {run_num}/{MAX_RUNS} (previous best: {g_best_words} words, off by {g_best_diff}) ===", flush=True)
                working_target = initial_working
                wpm = initial_wpm
                try:
                    script = generate_script(
                        storyline, analysis=analysis, mode="clip_synced",
                        clip_duration=clip_duration, wpm=wpm,
                    )
                    script, validation = validate_and_fix_script(script, max_retries=1, wpm=wpm)
                    script["validation"] = validation
                except Exception as e:
                    print(f"[script] rerun {run_num} failed: {e}", flush=True)
                    break
                actual_words = len((script.get("full_script") or "").split())

            r_best_script = script
            r_best_words = actual_words
            r_best_diff = abs(actual_words - target_words)
            r_best_working = working_target
            r_best_wpm = wpm
            r_attempts = [{
                "run": run_num,
                "attempt": 1,
                "working_target": round(working_target, 1),
                "wpm": round(wpm, 3),
                "actual_words": actual_words,
                "target_words": target_words,
                "diff": r_best_diff,
            }]
            print(f"[script] run {run_num} attempt 1: working={int(working_target)} (wpm={wpm:.2f}) -> {actual_words} words (desired: {int(target_words)}, off by {r_best_diff})", flush=True)

            attempt_num = 1
            while attempt_num < MAX_ATTEMPTS_PER_RUN:
                if r_best_diff <= 10:
                    print(f"[script] run {run_num}: OK - within +-10 ({r_best_diff} off)", flush=True)
                    break
                if actual_words <= 0:
                    break

                new_working = working_target * (target_words / actual_words)
                new_working = max(100, min(2000, new_working))
                max_step = working_target * 0.15
                if new_working > working_target + max_step:
                    new_working = working_target + max_step
                elif new_working < working_target - max_step:
                    new_working = working_target - max_step
                new_working = int(round(new_working))

                new_wpm = new_working / clip_duration
                new_wpm = max(1.5, min(5.0, new_wpm))

                print(f"[script] run {run_num} adjusting: {int(working_target)} -> {new_working} (off by {abs(actual_words - int(target_words))}, new wpm={new_wpm:.2f})", flush=True)
                working_target = new_working
                wpm = new_wpm
                attempt_num += 1

                try:
                    script = generate_script(
                        storyline, analysis=analysis, mode="clip_synced",
                        clip_duration=clip_duration, wpm=wpm,
                    )
                    script, validation = validate_and_fix_script(script, max_retries=1, wpm=wpm)
                    script["validation"] = validation
                except Exception as e:
                    print(f"[script] run {run_num} attempt {attempt_num} failed: {e}", flush=True)
                    break

                actual_words = len((script.get("full_script") or "").split())
                new_diff = abs(actual_words - target_words)

                r_attempts.append({
                    "run": run_num,
                    "attempt": attempt_num,
                    "working_target": round(working_target, 1),
                    "wpm": round(wpm, 3),
                    "actual_words": actual_words,
                    "target_words": target_words,
                    "diff": new_diff,
                })

                if new_diff < r_best_diff:
                    r_best_script = script
                    r_best_words = actual_words
                    r_best_diff = new_diff
                    r_best_working = working_target
                    r_best_wpm = wpm
                    print(f"[script] run {run_num} attempt {attempt_num}: {actual_words} words << NEW RUN BEST (off by {new_diff})", flush=True)
                else:
                    print(f"[script] run {run_num} attempt {attempt_num}: {actual_words} words (off by {new_diff})", flush=True)

            if r_best_diff < g_best_diff:
                g_best_script = r_best_script
                g_best_words = r_best_words
                g_best_diff = r_best_diff
                g_best_working = r_best_working
                g_best_wpm = r_best_wpm
            g_attempts.extend(r_attempts)

            if g_best_diff <= 10:
                break

        script = g_best_script
        actual_words = g_best_words
        script["total_words"] = actual_words
        script["target_words"] = target_words
        script["working_target_final"] = round(g_best_working, 1)
        script["word_count_attempts"] = g_attempts
        script["word_count_matched"] = g_best_diff <= 10

        if g_best_diff > 10:
            print(f"[script] NOTE: after {MAX_RUNS} runs, best was {actual_words} words (off by {g_best_diff}). Returning best.", flush=True)
        else:
            print(f"[script] SUCCESS: {actual_words} words (off by {g_best_diff})", flush=True)

'''

s = s[:start_idx] + new_code + s[end_idx:]
p.write_text(s, encoding="utf-8")
print("SUCCESS: v3 loop installed (up to 2 full runs)")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
