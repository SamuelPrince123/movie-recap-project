"""Script generator — produces a YouTube movie-recap narration script."""
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()


class ScriptSection(BaseModel):
    order: int = Field(description="1-based order in the narration")
    heading: str = Field(description="Short label for this section (e.g. 'The Call to Adventure')")
    narration: str = Field(
        description="The actual spoken narration for this section — 3-8 sentences, natural spoken English"
    )
    approx_duration_seconds: int = Field(
        description="Estimated spoken duration of this section's narration"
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


SCRIPT_PROMPT = """You are writing a professional YouTube movie-recap narration script.

You receive:
- A verified chronological storyline (acts, characters, climax, ending, themes, uncertainties).
- The movie title.
- Any warnings (e.g. clip mismatch).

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
- Provide the FULL SCRIPT as one continuous piece (for pasting into TTS) AND as ordered sections (for editing).
- Duration estimate: ~150 spoken words per minute. Round to nearest 5 seconds."""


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


def generate_script(storyline: dict) -> dict:
    """Generate a YouTube movie-recap narration script from a verified storyline."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")

    client = genai.Client(api_key=GEMINI_API_KEY)
    context = _format_storyline_for_prompt(storyline)

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=f"{context}\n\n{SCRIPT_PROMPT}",
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=RecapScript,
            temperature=0.6,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty script.")

    script = RecapScript.model_validate_json(response.text)
    return script.model_dump()
