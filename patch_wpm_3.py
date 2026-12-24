from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

changes = 0

# 1. Base rate string ("2.0 words/sec" → "3.0 words/sec")
if "2.0 words/sec" in s:
    s = s.replace("2.0 words/sec", "3.0 words/sec")
    changes += 1
    print("1/5 '2.0 words/sec' → '3.0 words/sec'")

# 2. Word count multiplier: safe_target * 2.0 → 3.0
if "safe_target * 2.0" in s:
    s = s.replace("safe_target * 2.0", "safe_target * 3.0")
    changes += 1
    print("2/5 safe_target * 2.0 → * 3.0")

# 3. WPM text: 120 wpm → 180 wpm
if "120 wpm" in s:
    s = s.replace("120 wpm", "180 wpm")
    changes += 1
    print("3/5 '120 wpm' → '180 wpm'")

# 4. Word count enforcement multipliers (if they exist):
#    T × 2.0 → T × 3.0
#    T × 1.6 → T × 2.4
#    T × 2.6 → T × 3.9
for old_m, new_m, label in [
    ("T × 2.0", "T × 3.0", "T×2.0"),
    ("T × 1.6", "T × 2.4", "T×1.6"),
    ("T × 2.6", "T × 3.9", "T×2.6"),
]:
    if old_m in s:
        s = s.replace(old_m, new_m)
        changes += 1
        print(f"4.{label} → updated")

# 5. Also update the worked example ("Section 11 has target 79 → 158 words")
#    Now: 79 × 3.0 = 237 words
for old_ex, new_ex in [
    ("needs ~158 words", "needs ~237 words"),
    ("OK: 127-205 words", "OK: 190-308 words"),
    ("NOT OK: 19 words", "NOT OK: 25 words"),
    ("NOT OK: 500 words", "NOT OK: 800 words"),
]:
    if old_ex in s:
        s = s.replace(old_ex, new_ex)
        changes += 1
        print(f"5/5 updated: '{old_ex}' → '{new_ex}'")

print(f"Total changes: {changes}")
if changes == 0:
    print("!! nothing changed — check file")
    raise SystemExit(1)

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: WPM 2.0→3.0 w/s (120→180 wpm), syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
