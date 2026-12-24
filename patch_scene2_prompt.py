from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

old = '''CONTENT RULES:
- Describe what's happening in each scene (in the human voice).'''

new = '''SPECIAL RULE FOR SECTION 2 (scene 2):
- Section 2's narration MUST be DELIBERATELY SHORT — only 6-8 words (3-4 seconds spoken).
- This creates an intentional ~6-7 second gap that plays original audio
  (dialogue, ambient, sound effects from the clip).
- Do NOT write full-length narration for section 2. Section 2 is a
  "short narration + original audio gap" beat.
- Example: "Suddenly, a wolf in uniform appears in the forest." (9 words, ~4.5s)
- All other sections (1, 3, 4, ..., 18): write ~20 words each (~10 seconds
  spoken) as normal.

CONTENT RULES:
- Describe what's happening in each scene (in the human voice).'''

if old not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: scene 2 short narration rule added to prompt")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
