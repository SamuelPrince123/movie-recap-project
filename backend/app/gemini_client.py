"""Shared Gemini client with retry and model fallback.

503 UNAVAILABLE = the model is temporarily overloaded (server-side capacity
issue, not a quota problem). We retry with exponential backoff and, if the
primary model stays unavailable, fall back to other free-tier Flash-Lite models.
"""
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()
_FALLBACK_RAW = os.getenv(
    "GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-2.5-flash-lite"
)
FALLBACK_MODELS = [m.strip() for m in _FALLBACK_RAW.split(",") if m.strip()]

# Primary first, then fallbacks (deduplicated, order preserved)
MODELS = [PRIMARY_MODEL] + [m for m in FALLBACK_MODELS if m != PRIMARY_MODEL]

RETRYABLE_CODES = {429, 500, 502, 503, 504}
ATTEMPTS_PER_MODEL = 3
INITIAL_DELAY = 3.0
MAX_DELAY = 30.0

_client = None


def get_client() -> genai.Client:
    """Return a cached Gemini client. Raises if the API key is missing."""
    global _client
    if _client is None:
        key = os.getenv("GEMINI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")
        _client = genai.Client(api_key=key)
    return _client


def _error_code(exc):
    for attr in ("code", "status_code"):
        v = getattr(exc, attr, None)
        if isinstance(v, int):
            return v
        if isinstance(v, str) and v.isdigit():
            return int(v)
    return None


def _is_retryable(exc) -> bool:
    if _error_code(exc) in RETRYABLE_CODES:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "503", "429", "unavailable", "overloaded",
            "rate limit", "resource exhausted", "try again",
        )
    )


def generate_content(**kwargs):
    """Call models.generate_content with retry + model fallback.

    Accepts the same kwargs as client.models.generate_content() except `model`.
    """
    client = get_client()
    last_error = None

    for model in MODELS:
        delay = INITIAL_DELAY
        for attempt in range(1, ATTEMPTS_PER_MODEL + 1):
            try:
                return client.models.generate_content(model=model, **kwargs)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if not _is_retryable(exc):
                    raise  # permanent error — don't waste time
                if attempt == ATTEMPTS_PER_MODEL:
                    print(
                        f"[gemini] {model}: gave up after {attempt} attempts "
                        f"({str(exc)[:120]})",
                        flush=True,
                    )
                    break
                print(
                    f"[gemini] {model}: attempt {attempt} failed "
                    f"({str(exc)[:120]}) — retrying in {delay:.0f}s",
                    flush=True,
                )
                time.sleep(delay)
                delay = min(delay * 2, MAX_DELAY)

    raise last_error
