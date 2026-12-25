from pathlib import Path
import re

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")
changes = 0

# 1. Remove "SPECIAL RULE FOR SECTION 2" block from prompt
# Match from "SPECIAL RULE FOR SECTION 2" up to (but not including) "CONTENT RULES:"
pattern = re.compile(
    r'\n*SPECIAL RULE FOR SECTION 2.*?(?=\nCONTENT RULES:)',
    re.DOTALL
)
s2 = pattern.sub('\n', s)
if s2 != s:
    s = s2
    changes += 1
    print("1/2 SPECIAL RULE FOR SECTION 2 removed from prompt")
else:
    print("!! 1/2 SPECIAL RULE FOR SECTION 2 not found")

# 2. Remove "if order == 2: continue" from _find_bad_sections
old_skip = '''        order = sec.get("order", 0)
        if order == 2:
            continue  # intentionally short scene 2 - skip
        target_dur = float(sec.get("target_duration_seconds", 0) or 0)'''

new_skip = '''        order = sec.get("order", 0)
        target_dur = float(sec.get("target_duration_seconds", 0) or 0)'''

if old_skip in s:
    s = s.replace(old_skip, new_skip, 1)
    changes += 1
    print("2/2 validator no longer skips section 2")
else:
    print("!! 2/2 skip-order-2 block not found")

print(f"\nTotal changes: {changes}")

if changes >= 1:
    p.write_text(s, encoding="utf-8")
    print("SUCCESS: script_generator updated — no more special scene 2")
else:
    print("!! Nothing changed — ABORTED")
    raise SystemExit(1)

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
