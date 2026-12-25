from pathlib import Path

p = Path("backend/app/gemini_analysis.py")
s = p.read_text(encoding="utf-8")

old = '''   - Each scene's action should be rich enough that 20 words of narration can
     be written about it later. Aim for 15-40 words per scene's action.'''

new = '''   - Each scene's action MUST BE RICH — enough that 40-60 words of narration
     can be written about it later. Aim for 40-60 words per scene's action.
   - Include: who is doing what, HOW they are doing it, WHERE exactly,
     WHAT the mood/lighting is, WHAT objects/movement are visible,
     WHAT the characters are feeling/expressing.
   - Do NOT write one-sentence descriptions like "Man fights in a building."
     Write full, vivid paragraphs describing what's visible.
   - Example GOOD (~50 words):
     "The man in the black jacket throws a heavy punch at the man in the
     white jacket, sending him stumbling backward into a stack of metal
     shelves. The shelves collapse with a loud crash, boxes and dust
     scattering across the industrial warehouse floor. Both men are
     breathing heavily, their eyes locked."
   - Example BAD (~12 words):
     "A brutal fight breaks out in the industrial building."'''

if old not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: analysis prompt now demands richer 40-60 word scene descriptions")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
