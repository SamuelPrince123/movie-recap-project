from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

# ---- 1. Add two new required fields to ScriptSection ----
old_class = '''class ScriptSection(BaseModel):
    order: int = Field(description="1-based order in the narration")
    heading: str = Field(description="Short label for this section")
    narration: str = Field(
        description="The actual spoken narration for this section — natural spoken English"
    )
    approx_duration_seconds: int = Field(
        description="Estimated spoken duration of this section's narration (150 words/min)"
    )'''

new_class = '''class ScriptSection(BaseModel):
    order: int = Field(description="1-based order in the narration")
    heading: str = Field(description="Short label for this section")
    narration: str = Field(
        description="The actual spoken narration for this section — natural spoken English"
    )
    approx_duration_seconds: int = Field(
        description="Estimated spoken duration of this section's narration (150 words/min)"
    )
    target_start_seconds: int = Field(
        description=(
            "(clip_synced mode) When this section's audio must START in the clip "
            "timeline (in seconds). Section 1 = 0. Each subsequent section's "
            "start = previous section's start + previous section's "
            "target_duration_seconds. "
            "(full_movie mode) Set to 0 — unused."
        )
    )
    target_duration_seconds: int = Field(
        description=(
            "(clip_synced mode) How long this section's audio must last "
            "(in seconds). Sections MUST tile the clip timeline perfectly: "
            "sum of all target_duration_seconds = clip_duration. "
            "last_start + last_duration = clip_duration. "
            "(full_movie mode) Set to approx_duration_seconds — unused."
        )
    )'''

if old_class not in s:
    print("!! ScriptSection class block not found")
    raise SystemExit(1)
s = s.replace(old_class, new_class, 1)
print("1/4 ScriptSection: two new timing fields added")

# ---- 2. Update SCRIPT_PROMPT_FULL — note the new fields aren't used ----
old_full_end = '''- Provide FULL SCRIPT as one continuous piece AND ordered sections.
- Duration: ~150 spoken words per minute. Round to nearest 5 seconds."""'''

new_full_end = '''- Provide FULL SCRIPT as one continuous piece AND ordered sections.
- Duration: ~150 spoken words per minute. Round to nearest 5 seconds.
- For target_start_seconds: SET TO 0 for every section (unused in full_movie mode).
- For target_duration_seconds: SET TO the same value as approx_duration_seconds
  for every section (unused in full_movie mode — but the field must be present)."""'''

if old_full_end not in s:
    print("!! full_movie prompt tail not found")
    raise SystemExit(1)
s = s.replace(old_full_end, new_full_end, 1)
print("2/4 full_movie prompt: field-fill instructions added")

# ---- 3. Rewrite the CLIP_SYNCED timing rules block ----
# Find the current rules block (1-6) and replace it entirely
start_marker = 'TIMING RULES (CRITICAL — do NOT break these to sound casual):'
end_marker = 'CONTENT RULES:'

idx1 = s.find(start_marker)
idx2 = s.find(end_marker)
if idx1 == -1 or idx2 == -1:
    print("!! clip_synced timing rules block not found")
    raise SystemExit(1)

new_rules = '''TIMING RULES (CRITICAL — do NOT break these to sound casual):

You receive CLIP SCENES with timestamps AND clip total duration.

The narration must TILE the clip timeline PERFECTLY, exactly filling
every second from 0 to clip_duration. No gaps, no overshoots.

Each section MUST include these two NEW fields:
  - target_start_seconds: when this section's audio starts (in seconds)
    * Section 1 = 0
    * Section[i] = Section[i-1].target_start_seconds
                   + Section[i-1].target_duration_seconds
  - target_duration_seconds: how long this section's audio lasts (seconds)

ABSOLUTE REQUIREMENT:
  * Section[0].target_start_seconds = 0
  * Each section's start = previous section's start + duration
  * Last section's (target_start + target_duration) = clip_duration (EXACTLY)
  * SUM of all target_duration_seconds = clip_duration (EXACTLY)

If clip_duration = 124s:
  CORRECT example:
    Section 1: start=0,   duration=12   (covers scenes 1-2 + gaps)
    Section 2: start=12,  duration=12   (scenes 3-4 + gaps)
    Section 3: start=24,  duration=18   (scene 5 + gap before it)
    Section 4: start=42,  duration=58   (long gap + backstory fill)
    Section 5: start=100, duration=24   (scene 6 + tail)
    -> sum = 12+12+18+58+24 = 124 ✓, last end = 100+24 = 124 ✓

  WRONG example (do NOT do this):
    Section 1: start=0, duration=5
    Section 2: start=6, duration=6
    -> leaves a 1s gap between section 1 end (5) and section 2 start (6)
    -> total = 11, not 124

IMPORTANT: gaps between detected scenes are STILL REAL TIME ON SCREEN.
Fill them with narration — a section that covers a gap + the next scene
should have target_duration_seconds EQUAL to (scene_end - prev_section_end).
You will narrate about backstory/context during the gap, then describe
the scene as it appears.

Also: approx_duration_seconds should be your estimate of how long the
narration text will actually take to speak (150 wpm = 2.5 words/sec).
Keep approx_duration_seconds close to target_duration_seconds (within
±3 seconds) so the TTS voice plays naturally without speedups. If a
section's text is much shorter/longer than its target slot, either add
more detail or trim.

Voice is CONTINUOUS from 0s to clip_duration. Never leave silent sections.

Start with 1-2 short sentences introducing the movie title and characters
currently on screen.

'''

s = s[:idx1] + new_rules + s[idx2:]
print("3/4 clip_synced prompt: full timing-field instructions added")

# ---- 4. Update the "safe_target" text block ----
old_target_block = '''    # Target 5 seconds SHORTER than the clip so TTS never overshoots (no loop)
    safe_target = max(1, clip_total - 5)'''

new_target_block = '''    # EXACT mode: sections tile the full clip duration, no safety buffer needed
    safe_target = clip_total'''

if old_target_block not in s:
    print("!! safe_target block not found")
    raise SystemExit(1)
s = s.replace(old_target_block, new_target_block, 1)

# ---- 5. Update the target lines that referenced "5 seconds SHORTER" ----
repls = [
    (
        'parts.append(f"TARGET NARRATION DURATION: {safe_target}s (5 seconds SHORTER than the clip)")',
        'parts.append(f"TARGET NARRATION DURATION: {safe_target}s (must EQUAL the clip total)")',
    ),
    (
        'parts.append(f"  - REQUIRED total narration duration: {safe_target}s (5 seconds SHORTER than the clip)")',
        'parts.append(f"  - REQUIRED total narration duration: {safe_target}s (EXACT)")',
    ),
    (
        'parts.append(f"  - DO NOT scale to the sum of scenes ({sum_of_scenes}s) - use the full {safe_target}s")',
        'parts.append(f"  - Sections must TILE 0 to {safe_target}s exactly; sum of target_duration_seconds = {safe_target}s")',
    ),
]

for i, (old_line, new_line) in enumerate(repls, start=1):
    if old_line in s:
        s = s.replace(old_line, new_line, 1)
        print(f"4.{i}/4 target text updated")
    else:
        print(f"4.{i}/4 target text NOT FOUND (skipping — might be fine)")

p.write_text(s, encoding="utf-8")
print("saved script_generator.py")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: script_generator.py updated with timing fields, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
