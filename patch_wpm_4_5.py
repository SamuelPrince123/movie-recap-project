from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

changes = 0

# 1. Base rate: 3.0 → 4.5 words/sec
if "3.0 words/sec" in s:
    s = s.replace("3.0 words/sec", "4.5 words/sec")
    changes += 1
    print("1/6 '3.0 words/sec' → '4.5 words/sec'")

# 2. safe_target * 3.0 → * 4.5
if "safe_target * 3.0" in s:
    s = s.replace("safe_target * 3.0", "safe_target * 4.5")
    changes += 1
    print("2/6 safe_target * 3.0 → * 4.5")

# 3. WPM number: 180 → 270
if "180 wpm" in s:
    s = s.replace("180 wpm", "270 wpm")
    changes += 1
    print("3/6 '180 wpm' → '270 wpm'")

# 4. Word count multipliers
for old_m, new_m, label in [
    ("T × 3.0", "T × 4.5", "T×3.0→4.5"),
    ("T × 2.4", "T × 3.6", "T×2.4→3.6"),
    ("T × 3.9", "T × 5.9", "T×3.9→5.9"),
]:
    if old_m in s:
        s = s.replace(old_m, new_m)
        changes += 1
        print(f"4/6 {label}")

# 5. Fix the worked example (79s → 10s)
for old_ex, new_ex in [
    ("Section 11 has target_duration_seconds = 79", "Section 3 has target_duration_seconds = 10"),
    ("needs ~237 words", "needs ~45 words"),
    ("OK: 190-308 words", "OK: 36-58 words"),
    ("NOT OK: 25 words", "NOT OK: 15 words (too short — will be padded with silence)"),
    ("NOT OK: 800 words", "NOT OK: 100 words (too long — will be sped up and cut)"),
]:
    if old_ex in s:
        s = s.replace(old_ex, new_ex)
        changes += 1
        print(f"5/6 fixed: '{old_ex[:40]}...'")

# 6. Add a concrete GOOD/BAD section example
anchor = "This is the single most important requirement in this entire prompt."
if anchor in s:
    addition = anchor + '''

CONCRETE EXAMPLES of a 10-second section (target = 10s):

GOOD (~45 words, 3 sentences):
  "Prue finds herself trapped in a vehicle deep within the dark forest,
   her heart racing as the trees blur past. A wolf in a red uniform blocks
   her path, its yellow eyes gleaming with menace as it demands she stop.
   She has nowhere to run and no one to help her."

BAD (~15 words, 1 short sentence — TOO SHORT, will be padded with silence):
  "Prue finds herself trapped in a vehicle."

Aim for 3 sentences per section. Each sentence ~12-15 words. Total 36-50 words.'''
    s = s.replace(anchor, addition, 1)
    changes += 1
    print("6/6 GOOD/BAD section examples added")

print(f"Total changes: {changes}")
if changes == 0:
    print("!! nothing changed — check file")
    raise SystemExit(1)

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: WPM 3.0→4.5 + worked example + concrete examples added")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
