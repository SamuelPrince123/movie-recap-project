"""Simple JSON settings store for runtime-editable settings.

Values saved to backend/settings.json — gitignored. Survives restarts.
Shared across all devices/browsers.
"""
import json
from pathlib import Path

SETTINGS_FILE = Path(__file__).resolve().parent.parent / "settings.json"


def _load() -> dict:
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save(data: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_setting(key: str, default=None):
    return _load().get(key, default)


def set_setting(key: str, value) -> None:
    data = _load()
    data[key] = value
    _save(data)
