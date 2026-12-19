"""Gemini video analysis module."""
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()


class CharacterAnalysis(BaseModel):
    name_or_description: str = Field(
        description="Name if heard/seen, or short descriptor like 'man in red jacket'"
    )
    physical_appearance: str = Field(description="Age, build, hair, face, visible features")
    clothing: str = Field(description="Clothing visible in the clip")
    distinguishing_features: str = Field(description="Scars, tattoos, glasses, unusual items")
    confidence: str = Field(description="high, medium, or low")


class SceneEntry(BaseModel):
    order: int = Field(description="1-based chronological order")
    approx_start_seconds: int
    approx_end_seconds: int
    location: str
    characters_present: list[str]
    action: str = Field(description="What happens in this scene")
    important_objects: list[str]


class VideoAnalysis(BaseModel):
    summary: str = Field(description="1-3 sentence overview of the clip")
    characters: list[CharacterAnalysis]
    locations: list[str]
    scenes: list[SceneEntry]
    events_chronological: list[str]
    visible_facts: list[str] = Field(description="Facts directly observable in the clip")
    inferred: list[str] = Field(description="Reasonable guesses that are not directly visible")
    cannot_determine: list[str] = Field(
        description="Important questions the clip does not answer"
    )


ANALYSIS_PROMPT = """You are analyzing a short clip from a movie. Watch carefully and describe ONLY what is visible.

Rules:
- Do NOT invent events, characters, or dialogue not present in the clip.
- Do NOT assume anything about the wider movie — you only have this 3-4 minute clip.
- If dialogue is present, summarize what is said, but do not fabricate lines.
- For each character, give a short descriptor if you don't know their name.
- Order scenes strictly chronologically.
- "visible_facts" = things you can point to in the footage.
- "inferred" = reasonable guesses not directly visible.
- "cannot_determine" = important questions the clip does not answer.

Return a complete structured analysis of the clip."""


def analyze_video(video_path: Path) -> dict:
    """Send a video to Gemini and return structured analysis as a dict."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")

    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    client = genai.Client(api_key=GEMINI_API_KEY)

    # 1. Upload to Gemini's File API
    uploaded = client.files.upload(file=str(video_path))

    # 2. Wait until Gemini finishes processing the video (can take 20-120s)
    deadline = time.time() + 600  # 10 minute max
    while uploaded.state == "PROCESSING":
        if time.time() > deadline:
            raise TimeoutError("Gemini took too long to process the video (10 min).")
        time.sleep(4)
        uploaded = client.files.get(name=uploaded.name)

    if uploaded.state == "FAILED":
        raise RuntimeError(f"Gemini failed to process the video: {uploaded.state}")

    # 3. Request structured analysis
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=[uploaded, ANALYSIS_PROMPT],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=VideoAnalysis,
            temperature=0.2,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    analysis = VideoAnalysis.model_validate_json(response.text)
    return analysis.model_dump()
