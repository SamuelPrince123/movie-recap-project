"""Music usage history — track which music has been used by which project.

Stored as backend/music_history.json (gitignored).
"""
import json
from datetime import datetime
from pathlib import Path

HISTORY_FILE = Path(__file__).resolve().parent.parent / "music_history.json"


def _load() -> dict:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save(data: dict) -> None:
    HISTORY_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def record_use(cache_key: str, project_id: int) -> None:
    """Record that project_id used the track with this cache_key."""
    data = _load()
    entry = data.get(cache_key, {})
    entry["project_id"] = project_id
    entry["last_used"] = datetime.utcnow().isoformat()
    entry["use_count"] = entry.get("use_count", 0) + 1
    data[cache_key] = entry
    _save(data)


def get_usage(cache_key: str):
    """Return usage dict for a cache_key, or None if never used."""
    return _load().get(cache_key)


def get_all_history() -> dict:
    return _load()
