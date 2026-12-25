"""Gemini video analysis module."""
import os
import subprocess
import time
from pathlib import Path

from dotenv import load_dotenv
from google.genai import types
from pydantic import BaseModel, Field

from backend.app.gemini_client import generate_content, get_client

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
    inferred: list[str] = Field(description="Reasonable guesses not directly visible")
    cannot_determine: list[str] = Field(
        description="Important questions the clip does not answer"
    )


ANALYSIS_PROMPT_TEMPLATE = """You are analyzing a short clip from a movie. Watch carefully and describe ONLY what is visible.

SCENE DETECTION RULES (CRITICAL - follow carefully):

1. Split the clip into 15-20 distinct scenes covering the ENTIRE duration, with NO gaps.
   - For a 3-minute clip: aim for 18 scenes.
   - For a 2-minute clip: aim for 12 scenes.
   - Each scene should last approximately 10 seconds (8-13s range).

2. TIMING must be exact:
   - First scene: approx_start_seconds = 0
   - Last scene: approx_end_seconds = EXACTLY the clip duration
   - NO GAPS: Scene N end should EQUAL Scene N+1 start (allow +-1s tolerance)
   - Sum of all (end - start) across all scenes = the clip duration

3. SCENE DESCRIPTION RULES:
   - Each scene MUST describe what's visible in that ~10-second window:
     location/setting, characters visible, action/movement, important objects,
     mood/lighting/atmosphere.
   - For quiet scenes (static shot, slow pan, dialogue): STILL describe the
     setting, background details, camera movement, subtle action, sounds.
   - Each scene's action MUST BE RICH — enough that 40-60 words of narration
     can be written about it later. Aim for 40-60 words per scene's action.
   - Include: who is doing what, HOW they are doing it, WHERE exactly,
     WHAT the mood/lighting is, WHAT objects/movement are visible,
     WHAT the characters are feeling/expressing.
   - Do NOT write one-sentence descriptions like "Man fights in a building."
     Write full, vivid paragraphs describing what's visible.
   - Example GOOD (~50 words):
     "The man in the black jacket throws a heavy punch at the man in the
     white jacket, sending him stumbling backward into a stack of metal
     shelves. The shelves collapse with a loud crash, boxes and dust
     scattering across the industrial warehouse floor. Both men are
     breathing heavily, their eyes locked."
   - Example BAD (~12 words):
     "A brutal fight breaks out in the industrial building."

4. CHARACTER CONSISTENCY:
   - Use the SAME descriptor for the same character across ALL scenes.
   - Example: if "man in green cap" appears in scenes 1, 5, 11, use
     "man in green cap" in every scene - never "the fisherman" elsewhere.

CRITICAL - CLIP DURATION CONSTRAINT:
The clip duration is EXACTLY {duration} seconds (measured by ffprobe).

TIMING RULES (MANDATORY):
- First scene: approx_start_seconds = 0
- Last scene: approx_end_seconds = {duration} (EXACT - not approximate)
- NO gaps: scene N end = scene N+1 start
- Number of scenes: aim for {expected_scenes} scenes (one per ~10 seconds)
- Sum of (end - start) for ALL scenes = {duration} seconds EXACTLY

VERIFY YOUR ARITHMETIC:
- If you output {expected_scenes} scenes and each is 6s, total = {wrong_total_check}s
  which is WRONG. It must match {duration}s.
- Each scene MUST be 8-13 seconds (average ~10s).
- Total MUST equal {duration} seconds.
- If your scene list does not sum to {duration}s, FIX IT before returning.

DO NOT INVENT:
- Do NOT invent events, characters, or dialogue not visible in the clip.
- Do NOT assume anything about the wider movie - you only have this clip.
- If dialogue is present, summarize what is said (do not fabricate lines).
- For each character, give a short descriptor if you do not know their name.

OTHER RULES:
- "visible_facts" = things you can point to in the footage.
- "inferred" = reasonable guesses not directly visible.
- "cannot_determine" = important questions the clip does not answer.

Return a complete structured analysis of the clip."""


def _ffprobe_duration(path: Path) -> float:
    """Return media duration in seconds using ffprobe."""
    r = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def analyze_video(video_path: Path) -> dict:
    """Send a video to Gemini and return structured analysis as a dict."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")

    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    try:
        clip_duration = _ffprobe_duration(video_path)
    except Exception as e:
        raise RuntimeError(f"Could not measure clip duration with ffprobe: {e}")

    expected_scenes = max(3, int(round(clip_duration / 10)))
    wrong_total_check = round(expected_scenes * 6)

    prompt = ANALYSIS_PROMPT_TEMPLATE.format(
        duration=round(clip_duration, 1),
        expected_scenes=expected_scenes,
        wrong_total_check=wrong_total_check,
    )

    client = get_client()

    uploaded = client.files.upload(file=str(video_path))

    deadline = time.time() + 600
    while uploaded.state == "PROCESSING":
        if time.time() > deadline:
            raise TimeoutError("Gemini took too long to process the video (10 min).")
        time.sleep(4)
        uploaded = client.files.get(name=uploaded.name)

    if uploaded.state == "FAILED":
        raise RuntimeError(f"Gemini failed to process the video: {uploaded.state}")

    response = generate_content(
        contents=[uploaded, prompt],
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
