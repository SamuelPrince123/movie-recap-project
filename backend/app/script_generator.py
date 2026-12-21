"""Script generator — full-movie or clip-synced YouTube movie-recap narration.

Two modes:
  - "full_movie"   (default): narrate the whole movie from the verified storyline
  - "clip_synced": narrate following the CLIP's scene timeline so audio matches visual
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


SCRIPT_PROMPT_FULL = """You are writing a professional YouTube movie-recap narration script.

You receive:
- A verified chronological storyline (acts, characters, climax, ending, themes, uncertainties).
- The movie title.

YOUR JOB:
- Write an ENGAGING narration script that tells the COMPLETE story of the movie from beginning to end.
- Tone: like a professional movie-recap channel — clear, dramatic where appropriate, smooth transitions.
- Format: spoken narration ONLY. No "Welcome back to the channel", no "don't forget to like and subscribe", no intro/outro fluff. Just the story.
- Structure: follow the storyline's chronological acts. Add brief character setups when each character first appears.
- Length: target roughly 90 seconds of spoken narration per act (about 220-260 words per act). Aim for a total of roughly 5-9 minutes.
- DO NOT invent scenes, characters, or dialogue not supported by the storyline.
- DO NOT copy any copyrighted dialogue or another creator's recap. Write in your own words.
- DO NOT mention the uploaded clip or that the clip didn't match the movie in the narration itself.
- If there are uncertainties, either skip them or describe them with soft phrasing like "it's implied" or "the film suggests".
- Provide the FULL SCRIPT as one continuous piece AND as ordered sections.
- Duration estimate: ~150 spoken words per minute. Round to nearest 5 seconds."""


SCRIPT_PROMPT_CLIP_SYNCED = """You are writing a YouTube movie-recap narration that is TIMED to match a specific movie clip.

The user has uploaded a 3-4 minute clip. You will narrate the FULL MOVIE, but you must structure the narration so each section lands at the SAME moment as the corresponding scene in the clip.

You receive:
- CLIP SCENES: a list of scenes with explicit start/end timestamps AND durations. These are what's on screen at each moment.
- FULL MOVIE STORYLINE: the complete verified storyline of the movie (for context — you'll weave in backstory and stakes).

YOUR JOB:
- Write narration sections that FOLLOW THE CLIP'S SCENE TIMELINE IN ORDER.
- Each section corresponds to one clip scene (or a couple of adjacent scenes).
- **CRITICAL TIMING RULE**: Each section's approx_duration_seconds MUST EQUAL the scene's duration (within ±1 second). Sum of section durations = clip duration. If section 1's scene is 6 seconds, section 1's narration should be ~15 words (6s × 2.5 words/s).
- Describe what is HAPPENING IN THAT SCENE. Weave in backstory and wider-movie context naturally, but the topic should match the visual.
- Start section 1 with 1-2 sentences introducing the movie and the character(s) we're seeing (title + premise + role).
- Tone: professional YouTube movie-recap — clear, dramatic where appropriate.
- NO intro/outro fluff. No "like and subscribe". Just narration.
- DO NOT invent scenes, characters, or dialogue not supported by the storyline or clip analysis.
- DO NOT mention "the clip" or that this is a clip — narrate as if telling the whole movie.
- If a scene's visible action is ambiguous, describe what's clearly happening and fill with brief context.

Format the sections so they will align PERFECTLY with the clip's scene timestamps when played back continuously. Provide the full_script as the concatenation of all section narrations."""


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
    """List clip scenes with explicit timestamps + context from the storyline."""
    parts = []

    parts.append("CLIP SCENES (chronological, with timestamps):")
    scenes = analysis.get("scenes") or []
    total = 0
    for s in scenes:
        start = int(s.get("approx_start_seconds", 0) or 0)
        end = int(s.get("approx_end_seconds", 0) or 0)
        dur = max(1, end - start)
        total = max(total, end)
        parts.append(f"\n  Scene {s.get('order', '?')}: {start}s → {end}s  (DURATION: {dur}s)")
        parts.append(f"    Location: {s.get('location', 'unknown')}")
        chars = s.get("characters_present") or []
        parts.append(f"    Characters: {', '.join(chars) if chars else '—'}")
        parts.append(f"    Action: {s.get('action', '')}")
        objs = s.get("important_objects") or []
        if objs:
            parts.append(f"    Key objects: {', '.join(objs)}")

    parts.append(f"\nCLIP TOTAL DURATION: {total}s  →  narration MUST total approximately {total}s")
    parts.append("(~150 spoken words per minute = ~2.5 words per second)")

    parts.append("\n\nFULL MOVIE STORYLINE (context only — NOT to be narrated verbatim):")
    parts.append(f"Title: {storyline.get('movie_title', '')}")
    parts.append(f"Logline: {storyline.get('logline', '')}")

    parts.append("Characters (context for backstory):")
    for c in storyline.get("characters", []):
        parts.append(f"  - {c['name']} ({c['role']}): {c['background']}")

    parts.append("Key story beats (for optional backstory):")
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
        temperature = 0.4  # lower temp → tighter timing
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
