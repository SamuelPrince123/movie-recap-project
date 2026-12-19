"""Comparison engine — compares clip analysis with online research."""
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()


class ConflictEntry(BaseModel):
    topic: str = Field(description="What is in disagreement")
    clip_says: str = Field(description="What the clip analysis claims")
    research_says: str = Field(description="What online research claims")
    resolution: str = Field(
        description="One of: unresolved, trust_clip, trust_research, both_correct"
    )
    notes: str = Field(description="Why this resolution")


class ComparisonReport(BaseModel):
    confirmed_matches: list[str] = Field(description="Things both sources agree on")
    additional_from_research: list[str] = Field(
        description="Info present in research but not in clip (expected — clip is short)"
    )
    missing_from_research: list[str] = Field(
        description="Info from clip that research does not cover"
    )
    conflicts: list[ConflictEntry] = Field(
        description="Real disagreements between sources"
    )
    unverified: list[str] = Field(description="Things neither source confirms")
    overall_confidence: str = Field(description="high, medium, or low")
    summary: str = Field(description="2-3 sentence overall assessment")


COMPARISON_PROMPT = """You are comparing two sources of information about a movie:

SOURCE A — Gemini's analysis of a SHORT 3-4 minute clip.
It shows only what is VISIBLE in the clip. The clip may be from anywhere in the movie (start, middle, or end).

SOURCE B — Online research (TMDB, OMDb/IMDb, Wikipedia).
It describes the COMPLETE movie, including events the clip does not show.

RULES:
1. A short clip cannot show everything. Information in Source B but absent from Source A is EXPECTED — this is NOT a conflict. Put it in "additional_from_research".
2. Only call something a "conflict" when Source A and Source B actively disagree about the SAME thing (e.g. clip shows a character alive, research says they died earlier).
3. NEVER invent details from the wider movie to explain the clip.
4. NEVER overwrite direct visual evidence with unsupported online claims without explanation.
5. If something cannot be resolved, mark resolution as "unresolved".
6. Be specific — name characters, scenes, events.
7. IMPORTANT: If Source A does not appear to be from the same movie as Source B (e.g. clip shows a tech video, research describes The Matrix), say so clearly at the start of "summary", set overall_confidence to "low", and put the mismatch in "missing_from_research".

Return a complete structured report."""


def _format_analysis_for_prompt(analysis: dict) -> str:
    parts = []
    parts.append(f"Summary: {analysis.get('summary', '')}")
    parts.append("\nEvents (chronological):")
    for e in analysis.get("events_chronological", []):
        parts.append(f"  - {e}")
    parts.append("\nCharacters:")
    for c in analysis.get("characters", []):
        parts.append(
            f"  - {c.get('name_or_description')}: {c.get('physical_appearance')} | "
            f"clothing: {c.get('clothing')}"
        )
    parts.append("\nVisible facts:")
    for f in analysis.get("visible_facts", []):
        parts.append(f"  - {f}")
    parts.append("\nCannot be determined from clip:")
    for c in analysis.get("cannot_determine", []):
        parts.append(f"  - {c}")
    return "\n".join(parts)


def _format_research_for_prompt(research: dict) -> str:
    parts = []
    tmdb = research.get("tmdb") or {}
    if tmdb.get("title"):
        parts.append(f"Title: {tmdb['title']} ({tmdb.get('release_date', '')})")
    if tmdb.get("overview"):
        parts.append(f"TMDB overview: {tmdb['overview']}")
    if tmdb.get("cast"):
        cast_str = ", ".join(
            f"{c['name']} as {c.get('character', '?')}" for c in tmdb["cast"][:10]
        )
        parts.append(f"Cast: {cast_str}")
    omdb = research.get("omdb") or {}
    if omdb.get("plot"):
        parts.append(f"\nOMDb plot: {omdb['plot']}")
    if research.get("wikipedia_plot"):
        parts.append(f"\nWikipedia plot:\n{research['wikipedia_plot']}")
    return "\n".join(parts)


def compare_sources(analysis: dict, research: dict) -> dict:
    """Compare Gemini clip analysis against online research."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")

    source_a = _format_analysis_for_prompt(analysis)
    source_b = _format_research_for_prompt(research)

    client = genai.Client(api_key=GEMINI_API_KEY)

    prompt = f"""SOURCE A (clip analysis):
{source_a}

SOURCE B (online research):
{source_b}

{COMPARISON_PROMPT}"""

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ComparisonReport,
            temperature=0.2,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty comparison.")

    report = ComparisonReport.model_validate_json(response.text)
    return report.model_dump()
