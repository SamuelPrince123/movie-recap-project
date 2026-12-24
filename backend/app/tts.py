"""Edge TTS module — free text-to-speech, no API key required."""
import asyncio
import time
from pathlib import Path

import edge_tts
import subprocess

# Module-level cache for voices (avoid hitting the network on every request)
_voices_cache = None
_voices_cache_time = 0.0
_VOICES_CACHE_TTL = 3600  # 1 hour


async def _list_voices_async():
    return await edge_tts.list_voices()


async def _generate_async(text: str, voice: str, rate: str, pitch: str, output_path: str):
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await communicate.save(output_path)


def _ffprobe_duration(path) -> float:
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


def get_voices_cached(lang_prefix: str = "en"):
    """Return a cached list of Edge TTS voices, filtered by language."""
    global _voices_cache, _voices_cache_time
    now = time.time()
    if _voices_cache is None or (now - _voices_cache_time) > _VOICES_CACHE_TTL:
        _voices_cache = asyncio.run(_list_voices_async())
        _voices_cache_time = now

    filtered = []
    for v in _voices_cache:
        if not v.get("Locale", "").startswith(lang_prefix):
            continue
        filtered.append({
            "name": v["ShortName"],
            "gender": v.get("Gender", "?"),
            "locale": v.get("Locale", ""),
            "friendly": v.get("FriendlyName", v["ShortName"]),
        })
    filtered.sort(key=lambda v: (v["locale"], v["gender"], v["name"]))
    return filtered


def generate_audio(text: str, voice: str, rate: str, pitch: str, output_path: Path) -> Path:
    """Generate an MP3 from text. Returns the output path."""
    if not text or not text.strip():
        raise ValueError("Text is empty.")
    if not voice:
        raise ValueError("Voice is required.")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        asyncio.run(_generate_async(text.strip(), voice, rate, pitch, str(output_path)))
    except Exception as e:
        raise RuntimeError(f"Edge TTS failed: {e}")

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Edge TTS produced no audio file.")

    return output_path


def generate_sections_audio(sections: list, voice: str, rate: str, pitch: str, output_dir) -> list:
    """Generate one MP3 per section (B1-exact mode).

    Args:
        sections: list of dicts with keys: order, heading, narration,
                  target_start_seconds, target_duration_seconds, approx_duration_seconds
        voice, rate, pitch: Edge TTS parameters
        output_dir: directory where section MP3s will be saved (Path or str)

    Returns:
        list of dicts (one per section) with:
        {order, filename, path, target_start_seconds, target_duration_seconds,
         actual_duration_seconds, text_length, heading}
    """
    from pathlib import Path as _Path

    out_dir = _Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for sec in sorted(sections, key=lambda x: int(x.get("order", 0) or 0)):
        order = int(sec.get("order", 0) or 0)
        narration = (sec.get("narration") or "").strip()
        if not narration:
            continue

        target_start = int(sec.get("target_start_seconds", 0) or 0)
        target_dur = int(sec.get("target_duration_seconds", 0) or 0)
        if target_dur <= 0:
            # fallback if timing fields missing
            target_dur = int(sec.get("approx_duration_seconds", 0) or 0)

        section_path = out_dir / f"section_{order}.mp3"

        try:
            asyncio.run(_generate_async(narration, voice, rate, pitch, str(section_path)))
        except Exception as e:
            raise RuntimeError(f"TTS failed on section {order}: {e}")

        if not section_path.exists() or section_path.stat().st_size == 0:
            raise RuntimeError(f"TTS produced no audio for section {order}")

        try:
            actual_dur = _ffprobe_duration(section_path)
        except Exception as e:
            raise RuntimeError(f"Could not measure section {order} audio: {e}")

        results.append({
            "order": order,
            "filename": section_path.name,
            "path": str(section_path),
            "target_start_seconds": target_start,
            "target_duration_seconds": target_dur,
            "actual_duration_seconds": round(actual_dur, 3),
            "text_length": len(narration),
            "heading": sec.get("heading", ""),
        })

    if not results:
        raise RuntimeError("No sections had narratable text.")

    return results
