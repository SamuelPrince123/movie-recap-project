"""Generate frontend/manifest.json for the Upload Desk (mobile-friendly)."""
import json
from datetime import datetime, timezone
from pathlib import Path

from backend.app.cloud_storage import generate_signed_url

MANIFEST_PATH = (
    Path(__file__).resolve().parent.parent.parent / "frontend" / "manifest.json"
)


def regenerate_manifest(entries: list) -> dict:
    """Write manifest.json with fresh signed URLs for all processed videos."""
    videos = []
    for p in entries:
        try:
            url = generate_signed_url(p["b2_key"])
        except Exception as e:
            url = None
            print(f"[manifest] signed URL failed for {p['b2_key']}: {e}", flush=True)
        # Sign music candidate URLs (new feature)
        music = []
        for mc in (p.get("music_candidates") or []):
            try:
                music_url = generate_signed_url(mc["b2_key"])
                music.append({
                    "title": mc["title"],
                    "artist": mc["artist"],
                    "license": mc["license"],
                    "license_url": mc.get("license_url", ""),
                    "source": mc.get("source", ""),
                    "page": mc.get("page", ""),
                    "duration": mc.get("duration"),
                    "attribution": mc.get("attribution", ""),
                    "url": music_url,
                })
            except Exception as e:
                print(f"[manifest] music sign failed for {mc.get('b2_key')}: {e}", flush=True)

        videos.append({
            "project_id": p["project_id"],
            "movie_title": p["movie_title"],
            "title": p["title"],
            "description": p.get("description", ""),
            "video_url": url,
            "file_size_bytes": p.get("file_size_bytes"),
            "duration_seconds": p.get("duration_seconds"),
            "uploaded_at": p.get("uploaded_at"),
            "music_candidates": music,
        })

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(videos),
        "videos": videos,
    }

    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
