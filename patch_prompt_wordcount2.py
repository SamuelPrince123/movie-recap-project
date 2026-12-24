from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

# Anchor on the actual text (from grep output)
old = '''Also: approx_duration_seconds should be your estimate of how long the
narration text will actually take to speak (120 wpm = 2.0 words/sec —
Edge TTS with en-CA-LiamNeural reads at ~120 wpm, NOT 120 wpm).'''

new = '''Also: approx_duration_seconds should be your estimate of how long the
narration text will actually take to speak (120 wpm = 2.0 words/sec —
Edge TTS with en-CA-LiamNeural reads at ~120 wpm, NOT 150 wpm).

*** WORD COUNT REQUIREMENT — MOST IMPORTANT CONSTRAINT ***
For EVERY section:
  - If target_duration_seconds = T, you MUST write approximately T × 2.0
    words of narration text in that section.
  - Count the words BEFORE finalizing.
  - Do NOT write fewer than T × 1.6 words (80% of target).
  - Do NOT write more than T × 2.6 words (130% of target).
  - If your first draft is too short, EXPAND it with more description,
    more beats from the scene, more character detail, more storyline context.
  - If your first draft is too long, TRIM it — but keep the essential beats.

Worked example:
  - Section 11 has target_duration_seconds = 79 → needs ~158 words.
  - OK: 127-205 words.
  - NOT OK: 19 words (too short — will be padded with silence)
  - NOT OK: 500 words (too long — will be sped up and cut)

If ANY section violates the word count:
  - The narration will either be sped up (fast, unnatural) or padded with
    silence (weird gap). Both are unacceptable.
  - Count every section's words carefully before returning.

This is the single most important requirement in this entire prompt.'''

if old not in s:
    print("!! anchor still not found")
    print("   searching for the text...")
    # Try to find just the buggy line
    if "reads at ~120 wpm, NOT 120 wpm" in s:
        print("   found 'reads at ~120 wpm, NOT 120 wpm' - shows the block exists")
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: prompt updated with word count enforcement + 150 wpm typo fixed")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
