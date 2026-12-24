from pathlib import Path

p = Path("backend/app/gemini_analysis.py")
s = p.read_text(encoding="utf-8")

old_prompt = '''ANALYSIS_PROMPT = """You are analyzing a short clip from a movie. Watch carefully and describe ONLY what is visible.

Rules:
- Do NOT invent events, characters, or dialogue not present in the clip.
- Do NOT assume anything about the wider movie — you only have this 3-4 minute clip.
- If dialogue is present, summarize what is said, but do not fabricate lines.
- For each character, give a short descriptor if you don't know their name.
- Order scenes strictly chronologically.
- "visible_facts" = things you can point to in the footage.
- "inferred" = reasonable guesses that are not directly visible.
- "cannot_determine" = important questions the clip does not answer.

Return a complete structured analysis of the clip."""'''

new_prompt = '''ANALYSIS_PROMPT = """You are analyzing a short clip from a movie. Watch carefully and describe ONLY what is visible.

SCENE DETECTION RULES (CRITICAL — follow carefully):

1. Split the clip into **15-20 distinct scenes** covering the ENTIRE duration, with NO gaps.
   - Target: **18 scenes for a 3-minute clip** (roughly 6 scenes per minute).
   - For a 2-minute clip: ~12 scenes. For a 4-minute clip: ~24 scenes.
   - Each scene should last approximately **10 seconds** (8-13s range).

2. TIMING must be exact:
   - First scene: approx_start_seconds = 0
   - Last scene: approx_end_seconds = EXACT total clip duration
   - **NO GAPS**: Scene N's approx_end_seconds should EQUAL Scene N+1's approx_start_seconds
     (allow ±1s tolerance, but try for exact)
   - Sum of all (end - start) across all scenes = total clip duration

3. Scene count enforcement:
   - For a 3-minute (180s) clip: MUST be between 15 and 20 scenes. Do NOT return fewer than 15.
   - Do NOT return more than 20 scenes.
   - Even if the footage is slow/quiet, still split into ~10-second chunks and describe each.

4. SCENE DESCRIPTION RULES:
   - Each scene MUST describe what's visible in that 10-second window:
     * location / setting
     * characters visible
     * action / movement
     * important objects
     * mood / lighting / atmosphere
   - For "quiet" scenes (static shot, slow pan, dialogue): STILL describe —
     include setting, background details, camera movement, subtle action, sounds.
   - Each scene's `action` should be rich enough that 20 words of narration can be written about it later.
     Aim for 15-40 words per scene's `action`.

5. CHARACTER CONSISTENCY:
   - Use the SAME descriptor for the same character across ALL scenes.
   - E.g. if "man in green cap" appears in scenes 1, 5, 11 — use "man in green cap"
     in every scene, never "the fisherman" or "the guy with the hat" elsewhere.
   - If unsure two appearances are the same person, use different descriptors and note in the action text.

DO NOT INVENT:
- Do NOT invent events, characters, or dialogue not visible in the clip.
- Do NOT assume anything about the wider movie — you only have this clip.
- If dialogue is present, summarize what's said (do not fabricate lines).
- For each character, give a short descriptor if you don't know their name.

OTHER RULES:
- "visible_facts" = things you can point to in the footage.
- "inferred" = reasonable guesses that are not directly visible.
- "cannot_determine" = important questions the clip does not answer.

Return a complete structured analysis of the clip."""'''

if old_prompt not in s:
    print("!! old ANALYSIS_PROMPT not found")
    print("   -- file may have been modified earlier; check manually --")
    raise SystemExit(1)

s = s.replace(old_prompt, new_prompt, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: ANALYSIS_PROMPT updated for 15-20 scenes with exact timing")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
