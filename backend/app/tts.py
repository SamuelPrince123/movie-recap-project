"""Edge TTS module — free text-to-speech, no API key required."""
import asyncio
import time
from pathlib import Path

import edge_tts

# Module-level cache for voices (avoid hitting the network on every request)
_voices_cache = None
_voices_cache_time = 0.0
_VOICES_CACHE_TTL = 3600  # 1 hour


async def _list_voices_async():
    return await edge_tts.list_voices()


async def _generate_async(text: str, voice: str, rate: str, pitch: str, output_path: str):
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await communicate.save(output_path)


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
