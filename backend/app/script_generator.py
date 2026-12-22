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
- Duration: ~150 spoken words per minute. Round to nearest 5 seconds."""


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
The user uploaded a 3-4 minute clip. You will narrate the FULL MOVIE, but
structured so narration sections align with the clip's timeline and total duration.

You receive:
- CLIP TOTAL DURATION (target total narration length in seconds)
- CLIP SCENES with explicit start/end timestamps
- GAPS between scenes (segments where no scene was detected — still real footage time)
- FULL MOVIE STORYLINE (context for backstory — NOT to be narrated verbatim)

1. TOTAL NARRATION MUST BE 5 SECONDS SHORTER THAN CLIP TOTAL DURATION
   (e.g. clip 180s -> narration ~175s). This gives a safety margin so the
   TTS engine never overshoots and the video never loops.
2. DO NOT scale down to the sum of detected scene durations. That sum can be
   much smaller than the clip total because of GAPS between scenes.
3. GAPS between scenes are REAL TIME ON SCREEN. Fill them with narration:
   - Short gaps (under 20s): expand the previous scene's narration with more
     detail, or a natural slow-down in pacing.
   - Long gaps (20s+): fill with backstory, character motivations, or wider
     storyline context from the FULL MOVIE STORYLINE — always in the human
     voice described above.
4. Voice is CONTINUOUS from 0s to the clip's end. Never leave silent sections.
5. The sum of all section approx_duration_seconds MUST equal approximately
   CLIP TOTAL DURATION MINUS 5 SECONDS.
6. Start with 1-2 short sentences introducing the movie title and characters
   currently on screen.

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


def _format_clip_scenes_for_prompt(analysis: dict, storyline: dict) -> str:
    """List clip scenes with explicit timestamps + GAPS + context from storyline."""
    parts = []

    scenes = analysis.get("scenes") or []

    # Determine clip total duration from the last scene's end
    clip_total = 0
    for s in scenes:
        end = int(s.get("approx_end_seconds", 0) or 0)
        clip_total = max(clip_total, end)

    # Target 5 seconds SHORTER than the clip so TTS never overshoots (no loop)
    safe_target = max(1, clip_total - 5)

    sum_of_scenes = sum(
        max(1, int(s.get("approx_end_seconds", 0) or 0) - int(s.get("approx_start_seconds", 0) or 0))
        for s in scenes
    )
    total_gap = max(0, clip_total - sum_of_scenes)

    parts.append(f"CLIP TOTAL DURATION: {clip_total}s")
    parts.append(f"TARGET NARRATION DURATION: {safe_target}s (5 seconds SHORTER than the clip)")
    parts.append(f"Target word count: approximately {int(safe_target * 2.5)} words (~2.5 words/sec)")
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
    parts.append(f"  - REQUIRED total narration duration: {safe_target}s (5 seconds SHORTER than the clip)")
    parts.append(f"  - REQUIRED total words: approximately {int(safe_target * 2.5)}")
    parts.append(f"  - DO NOT scale to the sum of scenes ({sum_of_scenes}s) - use the full {safe_target}s")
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


def generate_script(storyline: dict, analysis: dict = None, mode: str = "full_movie") -> dict:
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
        context = _format_clip_scenes_for_prompt(analysis, storyline)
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
