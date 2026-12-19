"""Storyline builder — assembles a complete chronological movie storyline."""
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()


class CharacterProfile(BaseModel):
    name: str
    role: str = Field(description="protagonist, antagonist, supporting, etc.")
    background: str = Field(description="What we know about this character before the story starts")
    arc: str = Field(description="How this character changes over the course of the movie")


class StoryBeat(BaseModel):
    order: int = Field(description="1-based chronological order in the full movie")
    title: str = Field(description="Short beat title, e.g. 'Neo meets Morpheus'")
    description: str = Field(description="What happens in this beat (2-4 sentences)")
    is_shown_in_clip: bool = Field(description="True if this beat appears in the 3-4 minute clip")
    confidence: str = Field(description="high, medium, or low")


class Storyline(BaseModel):
    movie_title: str
    logline: str = Field(description="One-sentence summary of the whole movie")
    characters: list[CharacterProfile]
    acts: list[StoryBeat] = Field(description="All beats in chronological order, grouped by narrative flow")
    climax: str = Field(description="The climax of the film")
    ending: str = Field(description="How the film ends and resolves")
    themes: list[str] = Field(description="Main themes of the movie")
    uncertainties: list[str] = Field(description="Anything that could not be verified")
    clip_matches_movie: bool = Field(
        description="True if the uploaded clip genuinely appears to be from this movie"
    )
    notes: str = Field(description="Any important warnings or notes about this storyline")


STORYLINE_PROMPT = """You are building a COMPLETE, VERIFIED, CHRONOLOGICAL storyline for a movie.

You have three inputs:

1. CLIP ANALYSIS — what Gemini saw in the user's 3-4 minute clip. It only shows what is VISIBLE in that short clip. The clip could be from anywhere in the movie (beginning, middle, or end).

2. ONLINE RESEARCH — TMDB, OMDb/IMDb, and Wikipedia describe the COMPLETE movie.

3. COMPARISON REPORT — highlights matches, gaps, conflicts, and any mismatch between the clip and the research.

YOUR JOB:
- Build the COMPLETE chronological storyline of the movie, from beginning to end.
- Use the research (Wikipedia plot especially) as your primary source for the full plot.
- Use the clip analysis to mark which story beats the clip actually SHOWS (is_shown_in_clip = true).
- If the comparison report says the clip does NOT match the movie, set clip_matches_movie = false and explain in `notes`. DO NOT force the clip into the storyline if it does not belong.
- DO NOT invent events, characters, or details not supported by the research.
- DO NOT copy dialogue or screenplays — describe events in your own words.
- DO NOT confuse the order in which information was discovered with the actual chronological order of the movie.
- Preserve uncertainty: anything that only one source claims, or that sources disagree on, goes into `uncertainties`.
- Group the beats into a natural narrative flow (setup → rising action → complications → climax → resolution).

Return a complete Storyline."""


def _format_for_prompt(analysis: dict, research: dict, comparison: dict, movie_title: str) -> str:
    parts = [f"MOVIE TITLE (from user): {movie_title}\n"]

    parts.append("=== CLIP ANALYSIS ===")
    parts.append(f"Summary: {analysis.get('summary', '')}")
    parts.append("Events in clip:")
    for e in analysis.get("events_chronological", []):
        parts.append(f"  - {e}")

    parts.append("\n=== ONLINE RESEARCH ===")
    tmdb = research.get("tmdb") or {}
    if tmdb.get("overview"):
        parts.append(f"TMDB overview: {tmdb['overview']}")
    if tmdb.get("cast"):
        cast_str = ", ".join(
            f"{c['name']} as {c.get('character', '?')}" for c in tmdb["cast"][:12]
        )
        parts.append(f"Cast: {cast_str}")
    omdb = research.get("omdb") or {}
    if omdb.get("plot"):
        parts.append(f"\nOMDb plot: {omdb['plot']}")
    if research.get("wikipedia_plot"):
        parts.append(f"\nWikipedia plot:\n{research['wikipedia_plot']}")

    parts.append("\n=== COMPARISON REPORT ===")
    parts.append(f"Overall confidence: {comparison.get('overall_confidence', 'unknown')}")
    parts.append(f"Summary: {comparison.get('summary', '')}")
    if comparison.get("conflicts"):
        parts.append("Conflicts:")
        for c in comparison["conflicts"]:
            parts.append(
                f"  - {c.get('topic')}: clip says '{c.get('clip_says')}', "
                f"research says '{c.get('research_says')}' (resolution: {c.get('resolution')})"
            )
    if comparison.get("unverified"):
        parts.append("Unverified:")
        for u in comparison["unverified"]:
            parts.append(f"  - {u}")

    return "\n".join(parts)


def build_storyline(
    analysis: dict, research: dict, comparison: dict, movie_title: str
) -> dict:
    """Build a complete chronological storyline from all three sources."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")

    client = genai.Client(api_key=GEMINI_API_KEY)
    context = _format_for_prompt(analysis, research, comparison, movie_title)

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=f"{context}\n\n{STORYLINE_PROMPT}",
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=Storyline,
            temperature=0.2,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty storyline.")

    storyline = Storyline.model_validate_json(response.text)
    return storyline.model_dump()
