from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

changes = 0

# 1. 4.5 words/sec → 5.5
if "4.5 words/sec" in s:
    s = s.replace("4.5 words/sec", "5.5 words/sec")
    changes += 1
    print("1/5 '4.5 words/sec' → '5.5 words/sec'")

# 2. safe_target * 4.5 → * 5.5
if "safe_target * 4.5" in s:
    s = s.replace("safe_target * 4.5", "safe_target * 5.5")
    changes += 1
    print("2/5 safe_target * 4.5 → * 5.5")

# 3. 270 wpm → 330 wpm
if "270 wpm" in s:
    s = s.replace("270 wpm", "330 wpm")
    changes += 1
    print("3/5 '270 wpm' → '330 wpm'")

# 4. Word count enforcement multipliers
for old_m, new_m in [
    ("T × 4.5", "T × 5.5"),
    ("T × 3.6", "T × 4.4"),
    ("T × 5.9", "T × 7.2"),
]:
    if old_m in s:
        s = s.replace(old_m, new_m)
        changes += 1
        print(f"4/5 {old_m} → {new_m}")

# 5. Update worked examples
for old_ex, new_ex in [
    ("needs ~45 words", "needs ~55 words"),
    ("OK: 36-58 words", "OK: 44-71 words"),
    ("NOT OK: 15 words", "NOT OK: 18 words"),
    ("NOT OK: 100 words", "NOT OK: 120 words"),
    ("GOOD (~45 words, 3 sentences)", "GOOD (~55 words, 3-4 sentences)"),
    ("Total 36-50 words", "Total 44-62 words"),
]:
    if old_ex in s:
        s = s.replace(old_ex, new_ex)
        changes += 1
        print(f"5/5 updated: '{old_ex[:40]}'")

print(f"Total changes: {changes}")
if changes == 0:
    print("!! nothing changed")
    raise SystemExit(1)

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: WPM 4.5 → 5.5 (270 → 330 wpm), syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
