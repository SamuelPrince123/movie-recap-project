from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

old_guidance = '''approx_duration_seconds should be your estimate of how long the
narration text will actually take to speak (120 wpm = 2.0 words/sec —
Edge TTS with en-CA-LiamNeural reads at ~120 wpm, NOT 150 wpm). Keep
approx_duration_seconds close to target_duration_seconds (within
±3 seconds) so the TTS voice plays naturally without speedups. If a
section's text is much shorter/longer than its target slot, either add
more detail or trim.'''

new_guidance = '''approx_duration_seconds should be your estimate of how long the
narration text will actually take to speak (120 wpm = 2.0 words/sec —
Edge TTS with en-CA-LiamNeural reads at ~120 wpm, NOT 150 wpm). Keep
approx_duration_seconds close to target_duration_seconds (within
±3 seconds) so the TTS voice plays naturally without speedups.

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

if old_guidance not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(old_guidance, new_guidance, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: prompt updated with explicit word count enforcement")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
