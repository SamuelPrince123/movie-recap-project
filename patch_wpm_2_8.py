from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")
changes = 0

# 1. Rate string
if "3.2 words/sec" in s:
    s = s.replace("3.2 words/sec", "2.8 words/sec"); changes += 1; print("1/7 3.2→2.8 words/sec")

# 2. Multiplier
if "safe_target * 3.2" in s:
    s = s.replace("safe_target * 3.2", "safe_target * 2.8"); changes += 1; print("2/7 safe_target * 3.2→*2.8")

# 3. WPM text
if "190 wpm" in s:
    s = s.replace("190 wpm", "170 wpm"); changes += 1; print("3/7 190→170 wpm")

# 4. Enforcement multipliers
for old_m, new_m in [("T × 3.2", "T × 2.8"), ("T × 2.6", "T × 2.24"), ("T × 4.2", "T × 3.64")]:
    if old_m in s:
        s = s.replace(old_m, new_m); changes += 1; print(f"4/7 {old_m}→{new_m}")

# 5. Worked example numbers
for old_ex, new_ex in [
    ("needs ~32 words", "needs ~28 words"),
    ("OK: 26-42 words", "OK: 23-36 words"),
    ("NOT OK: 12 words", "NOT OK: 10 words"),
    ("NOT OK: 70 words", "NOT OK: 60 words"),
    ("GOOD (~32 words, 3 sentences)", "GOOD (~28 words, 3 sentences)"),
    ("Total 26-42 words", "Total 23-36 words"),
]:
    if old_ex in s:
        s = s.replace(old_ex, new_ex); changes += 1; print(f"5/7 '{old_ex[:30]}'→updated")

# 6. Validator default wpm
if "def _find_bad_sections(sections, wpm=3.2, low=0.85, high=1.15):" in s:
    s = s.replace(
        "def _find_bad_sections(sections, wpm=3.2, low=0.85, high=1.15):",
        "def _find_bad_sections(sections, wpm=2.8, low=0.85, high=1.15):",
        1,
    )
    changes += 1
    print("6/7 validator wpm 3.2→2.8")

# 7. validate_and_fix_script local wpm var
if "    wpm = 3.2" in s:
    s = s.replace("    wpm = 3.2", "    wpm = 2.8", 1)
    changes += 1
    print("7/7 validate_and_fix_script wpm 3.2→2.8")

print(f"\nTotal changes: {changes}")
if changes == 0:
    print("!! nothing changed")
    raise SystemExit(1)

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: WPM 3.2→2.8 for validator + prompt, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
