"""Script generator — full-movie or clip-synced YouTube movie-recap narration.

Two modes:
  - "full_movie"   (default): narrate the whole movie from the verified storyline
  - "clip_synced": narrate following the CLIP's timeline so audio matches visual
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from google.genai import types
from pydantic import BaseModel, Field

from backend.app.gemini_client import generate_content

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()


class ScriptSection(BaseModel):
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
    )


class RecapScript(BaseModel):
    movie_title: str
    full_script: str = Field(
        description="The complete narration as one continuous piece, ready to paste into TTS"
    )
    sections: list[ScriptSection] = Field(
        description="The narration broken into labelled sections (for editing)"
    )
    estimated_total_duration_seconds: int
    source_notes: list[str] = Field(
        description="Notes about which sources were used and any uncertainties carried over"
    )


SCRIPT_PROMPT_FULL = """You are writing a YouTube movie-recap narration script.

YOU ARE TELLING A STORY TO A FRIEND — NOT READING A WIKI PAGE.

VOICE RULES (CRITICAL — follow every one):
- Write like a real YouTuber talking to their audience. Warm, casual, clear.
- SHORT SENTENCES. 8-14 words. Break long thoughts into 2-3 shorter ones.
- SIMPLE EVERYDAY WORDS. "scared" not "frightened", "big" not "enormous",
  "grabs" not "procures", "decides" not "endeavors", "runs" not "proceeds".
- USE CONTRACTIONS. "he's", "she'll", "doesn't", "it's", "won't".
- TALK DIRECTLY. "Here's what happens next…", "But then everything changes.",
  "So he does something you wouldn't expect."
- AVOID FORMAL OR ROBOTIC WORDS: never use "subsequently", "commenced",
  "endeavored", "proceeded to", "in the wake of", "utilizing", "ascertain".
- AVOID PASSIVE VOICE. Say "the gangster grabs him", not "he is grabbed by the gangster".
- VARY SENTENCE LENGTH. Short. Then medium. Then short again. Natural rhythm.
- NO STIFF TRANSITIONS. Skip "Furthermore", "Moreover", "In addition".
  Use "But", "So", "Then", "And then", "Now", "Here's the thing".
- NO ROBOTIC PERFECTION. Small imperfections make it sound human — but stay
  clean and professional. Not slang.

THE STORY MUST STILL BE ACCURATE. Simple language, correct facts.

You receive:
- A verified chronological storyline (acts, characters, climax, ending, themes, uncertainties).
- The movie title.

YOUR JOB:
- Tell the COMPLETE story from beginning to end, in the human voice above.
- Follow the storyline's chronological acts.
- Introduce each character briefly when they first appear.
- Target roughly 90 seconds of narration per act (about 220-260 words per act).
  Aim for 5-9 minutes total.
- DO NOT invent scenes, characters, or dialogue not supported by the storyline.
- DO NOT copy dialogue or another creator's recap. Write in your own words.
- DO NOT mention "the clip" or that this is a recap video in the narration itself.
- For uncertainties, use soft phrasing: "it seems like", "the movie hints that".
- Provide FULL SCRIPT as one continuous piece AND ordered sections.
- Duration: ~120 spoken words per minute. Round to nearest 5 seconds.
- For target_start_seconds: SET TO 0 for every section (unused in full_movie mode).
- For target_duration_seconds: SET TO the same value as approx_duration_seconds
  for every section (unused in full_movie mode — but the field must be present)."""


SCRIPT_PROMPT_CLIP_SYNCED = """You are writing a YouTube movie-recap narration that is TIMED to match a specific movie clip.

YOU ARE TELLING A STORY TO A FRIEND — NOT READING A WIKI PAGE.

VOICE RULES (CRITICAL — follow every one):
- Write like a real YouTuber talking to their audience. Warm, casual, clear.
- SHORT SENTENCES. 8-14 words. Break long thoughts into 2-3 shorter ones.
- SIMPLE EVERYDAY WORDS. "scared" not "frightened", "big" not "enormous",
  "grabs" not "procures", "decides" not "endeavors", "runs" not "proceeds".
- USE CONTRACTIONS. "he's", "she'll", "doesn't", "it's", "won't".
- TALK DIRECTLY. "Here's what happens next…", "But then everything changes."
- AVOID FORMAL OR ROBOTIC WORDS: never use "subsequently", "commenced",
  "endeavored", "proceeded to", "in the wake of", "utilizing", "ascertain".
- AVOID PASSIVE VOICE. Say "the gangster grabs him", not "he is grabbed by the gangster".
- VARY SENTENCE LENGTH. Short. Medium. Short. Natural rhythm.
- NO STIFF TRANSITIONS. Use "But", "So", "Then", "And then", "Now".
- NO ROBOTIC PERFECTION. Small imperfections sound human — stay clean and professional.

TIMING RULES (CRITICAL — do NOT break these to sound casual):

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
narration text will actually take to speak (330 wpm = 5.5 words/sec —
Edge TTS with en-CA-LiamNeural reads at ~330 wpm, NOT 150 wpm).

*** WORD COUNT REQUIREMENT — MOST IMPORTANT CONSTRAINT ***
For EVERY section:
  - If target_duration_seconds = T, you MUST write approximately T × 5.5
    words of narration text in that section.
  - Count the words BEFORE finalizing.
  - Do NOT write fewer than T × 4.4 words (80% of target).
  - Do NOT write more than T × 7.2 words (130% of target).
  - If your first draft is too short, EXPAND it with more description,
    more beats from the scene, more character detail, more storyline context.
  - If your first draft is too long, TRIM it — but keep the essential beats.

Worked example:
  - Section 3 has target_duration_seconds = 10 → needs ~55 words.
  - OK: 44-71 words.
  - NOT OK: 18 words (too short — will be padded with silence) (too short — will be padded with silence)
  - NOT OK: 120 words (too long — will be sped up and cut) (too long — will be sped up and cut)

If ANY section violates the word count:
  - The narration will either be sped up (fast, unnatural) or padded with
    silence (weird gap). Both are unacceptable.
  - Count every section's words carefully before returning.

This is the single most important requirement in this entire prompt.

CONCRETE EXAMPLES of a 10-second section (target = 10s):

GOOD (~55 words, 3-4 sentences):
  "Prue finds herself trapped in a vehicle deep within the dark forest,
   her heart racing as the trees blur past. A wolf in a red uniform blocks
   her path, its yellow eyes gleaming with menace as it demands she stop.
   She has nowhere to run and no one to help her."

BAD (~15 words, 1 short sentence — TOO SHORT, will be padded with silence):
  "Prue finds herself trapped in a vehicle."

Aim for 3 sentences per section. Each sentence ~12-15 words. Total 44-62 words.
Keep approx_duration_seconds close to target_duration_seconds (within
±3 seconds) so the TTS voice plays naturally without speedups. If a
section's text is much shorter/longer than its target slot, either add
more detail or trim.

Voice is CONTINUOUS from 0s to clip_duration. Never leave silent sections.

Start with 1-2 short sentences introducing the movie title and characters
currently on screen.

SPECIAL RULE FOR SECTION 2 (scene 2):
- Section 2's narration MUST be DELIBERATELY SHORT — only 6-8 words (3-4 seconds spoken).
- This creates an intentional ~6-7 second gap that plays original audio
  (dialogue, ambient, sound effects from the clip).
- Do NOT write full-length narration for section 2. Section 2 is a
  "short narration + original audio gap" beat.
- Example: "Suddenly, a wolf in uniform appears in the forest." (9 words, ~4.5s)
- All other sections (1, 3, 4, ..., 18): write ~20 words each (~10 seconds
  spoken) as normal.

CONTENT RULES:
- Describe what's happening in each scene (in the human voice).
- Use storyline context during gaps to fill — never invent scenes.
- NO intro/outro fluff. No "like and subscribe". Just narration.
- DO NOT mention "the clip" or that this is a recap video in the narration.
- DO NOT invent scenes, characters, or dialogue not supported by the storyline
  or clip analysis.

Provide full_script as the concatenation of all section narrations."""


def _format_storyline_for_prompt(storyline: dict) -> str:
    parts = [f"MOVIE TITLE: {storyline.get('movie_title', '')}\n"]
    parts.append(f"LOGLINE: {storyline.get('logline', '')}\n")

    parts.append("CHARACTERS:")
    for c in storyline.get("characters", []):
        parts.append(
            f"  - {c['name']} ({c['role']}): {c['background']} Arc: {c['arc']}"
        )

    parts.append("\nCHRONOLOGICAL ACTS:")
    for a in storyline.get("acts", []):
        parts.append(f"  {a['order']}. {a['title']}: {a['description']}")

    parts.append(f"\nCLIMAX: {storyline.get('climax', '')}")
    parts.append(f"ENDING: {storyline.get('ending', '')}")

    parts.append("\nTHEMES:")
    for t in storyline.get("themes", []):
        parts.append(f"  - {t}")

    if storyline.get("uncertainties"):
        parts.append("\nUNCERTAINTIES:")
        for u in storyline["uncertainties"]:
            parts.append(f"  - {u}")

    if storyline.get("clip_matches_movie") is False:
        parts.append(
            "\nNOTE: the uploaded clip did NOT match this movie. "
            "The storyline was built from online research only. Ignore the clip."
        )

    return "\n".join(parts)


def _format_clip_scenes_for_prompt(analysis: dict, storyline: dict, clip_duration: float = None) -> str:
    """List clip scenes with explicit timestamps + GAPS + context from storyline."""
    parts = []

    scenes = analysis.get("scenes") or []

    # Determine clip total duration from the last scene's end
    # Compute scene-based total as a sanity check
    scene_max_end = 0
    for s in scenes:
        end = int(s.get("approx_end_seconds", 0) or 0)
        scene_max_end = max(scene_max_end, end)

    # Authoritative duration: use ffprobe-measured clip_duration if provided
    if clip_duration and clip_duration > 0:
        clip_total = clip_duration
        # If scene timestamps exceed the real clip (bad analysis), scale them down
        if scene_max_end > clip_duration + 2:
            scale = clip_duration / scene_max_end
            print(f"[prompt] WARNING: scene timestamps end at {scene_max_end}s but real clip is {clip_duration:.1f}s — scaling by {scale:.3f}", flush=True)
            scenes = [
                {
                    **s,
                    "approx_start_seconds": int(round((s.get("approx_start_seconds", 0) or 0) * scale)),
                    "approx_end_seconds": int(round((s.get("approx_end_seconds", 0) or 0) * scale)),
                }
                for s in scenes
            ]
    else:
        # No ffprobe data — fall back to scene-based total (old behavior)
        clip_total = scene_max_end
        print(f"[prompt] WARNING: no clip_duration provided — using scene-based total {clip_total}s", flush=True)

    # EXACT mode: sections tile the full clip duration
    safe_target = clip_total

    sum_of_scenes = sum(
        max(1, int(s.get("approx_end_seconds", 0) or 0) - int(s.get("approx_start_seconds", 0) or 0))
        for s in scenes
    )
    total_gap = max(0, clip_total - sum_of_scenes)

    parts.append(f"CLIP TOTAL DURATION: {clip_total}s")
    parts.append(f"TARGET NARRATION DURATION: {safe_target}s (must EQUAL the clip total)")
    parts.append(f"Target word count: approximately {int(safe_target * 5.5)} words (~5.5 words/sec — Edge TTS real rate is ~330 wpm)")
    parts.append("")
    parts.append(f"Detected scenes sum: {sum_of_scenes}s  |  Gaps between scenes: {total_gap}s")
    parts.append("You MUST distribute narration across the FULL clip, including gaps.")
    parts.append("")
    parts.append("CLIP SCENES + GAPS (chronological):")

    prev_end = 0
    for s in scenes:
        start = int(s.get("approx_start_seconds", 0) or 0)
        end = int(s.get("approx_end_seconds", 0) or 0)
        dur = max(1, end - start)

        # Gap BEFORE this scene
        if start > prev_end:
            gap = start - prev_end
            parts.append(f"\n  GAP: {prev_end}s -> {start}s  (GAP DURATION: {gap}s)")
            if gap >= 20:
                parts.append("    LONG GAP - fill with backstory, character motivations, or wider storyline context.")
            else:
                parts.append("    Short gap - expand the previous scene's narration to cover this time.")

        parts.append(f"\n  Scene {s.get('order', '?')}: {start}s -> {end}s  (DURATION: {dur}s)")
        parts.append(f"    Location: {s.get('location', 'unknown')}")
        chars = s.get("characters_present") or []
        parts.append(f"    Characters: {', '.join(chars) if chars else '- none -'}")
        parts.append(f"    Action: {s.get('action', '')}")
        objs = s.get("important_objects") or []
        if objs:
            parts.append(f"    Key objects: {', '.join(objs)}")

        prev_end = end

    # Tail gap after last scene
    if clip_total > prev_end:
        tail = clip_total - prev_end
        parts.append(f"\n  TAIL GAP: {prev_end}s -> {clip_total}s  (DURATION: {tail}s)")
        parts.append("    Extend the final scene's narration to cover this tail time.")

    parts.append("")
    parts.append("=" * 60)
    parts.append("TIMING SUMMARY:")
    parts.append(f"  - Clip total duration: {clip_total}s")
    parts.append(f"  - Sum of scene durations: {sum_of_scenes}s")
    parts.append(f"  - Sum of gaps: {total_gap}s")
    parts.append(f"  - REQUIRED total narration duration: {safe_target}s (EXACT)")
    parts.append(f"  - REQUIRED total words: approximately {int(safe_target * 5.5)}")
    parts.append(f"  - Sections must TILE 0 to {safe_target}s exactly; sum of target_duration_seconds = {safe_target}s")
    parts.append("=" * 60)

    parts.append("\n\nFULL MOVIE STORYLINE (context only - NOT to be narrated verbatim):")
    parts.append(f"Title: {storyline.get('movie_title', '')}")
    parts.append(f"Logline: {storyline.get('logline', '')}")

    parts.append("\nCharacters (context for backstory during gaps):")
    for c in storyline.get("characters", []):
        parts.append(f"  - {c['name']} ({c['role']}): {c['background']}")

    parts.append("\nKey story beats (for optional backstory / gap-fill):")
    for a in storyline.get("acts", []):
        parts.append(f"  {a['order']}. {a['title']}: {a['description']}")

    return "\n".join(parts)


def generate_script(storyline: dict, analysis: dict = None, mode: str = "full_movie", clip_duration: float = None) -> dict:
    """Generate a YouTube movie-recap narration script.

    Args:
        storyline: verified chronological storyline from storyline builder
        analysis: Gemini clip analysis (required for mode="clip_synced")
        mode: "full_movie" (default) or "clip_synced"

    Returns:
        dict matching RecapScript schema, plus "mode" field
    """
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")

    if mode not in ("full_movie", "clip_synced"):
        raise ValueError(f"Unknown mode: {mode}")

    if mode == "clip_synced":
        if not analysis:
            raise ValueError(
                "clip_synced mode requires the clip analysis. "
                "Run Gemini analysis first, or use mode='full_movie'."
            )
        context = _format_clip_scenes_for_prompt(analysis, storyline, clip_duration=clip_duration)
        prompt = SCRIPT_PROMPT_CLIP_SYNCED
        temperature = 0.4  # lower temp -> tighter timing
    else:
        context = _format_storyline_for_prompt(storyline)
        prompt = SCRIPT_PROMPT_FULL
        temperature = 0.6

    response = generate_content(
        contents=f"{context}\n\n{prompt}",
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=RecapScript,
            temperature=temperature,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty script.")

    script = RecapScript.model_validate_json(response.text)
    data = script.model_dump()
    data["mode"] = mode
    return data
