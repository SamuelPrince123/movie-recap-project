from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

# 1. Add _ensure_music_for_project right after _build_youtube_metadata
anchor = '    return {"suggested_title": title, "suggested_description": "\\n".join(lines)}'

music_fn = anchor + '''


def _ensure_music_for_project(db: Session, project, job, result: dict) -> dict:
    """Search + download + upload music tracks for a project (once).

    Idempotent — skips if music_candidates already exists (even empty list).
    Returns updated result dict (must be written back to job.result_json).
    """
    if "music_candidates" in result:
        return result  # already tried (empty list = tried, none found)

    # Get genres + themes for a search query
    genres = []
    research_job = _latest_completed_job(db, project.id, "research")
    if research_job and research_job.result_json:
        try:
            research = json.loads(research_job.result_json)
            tmdb = research.get("tmdb") or {}
            genres = tmdb.get("genres") or []
        except Exception:
            pass

    themes = []
    storyline_job = _latest_completed_job(db, project.id, "storyline")
    if storyline_job and storyline_job.result_json:
        try:
            storyline = json.loads(storyline_job.result_json)
            themes = storyline.get("themes") or []
        except Exception:
            pass

    from backend.app.music import derive_query, find_music, download_track
    from backend.app.cloud_storage import upload_file as _b2_upload

    query = derive_query(genres=genres, themes=themes)
    print(f"[music] project {project.id}: searching '{query}'", flush=True)

    try:
        candidates = find_music(query, limit=3)
    except Exception as e:
        print(f"[music] project {project.id}: find_music failed: {e}", flush=True)
        result["music_candidates"] = []
        return result

    if not candidates:
        print(f"[music] project {project.id}: no tracks found", flush=True)
        result["music_candidates"] = []
        return result

    tmp_dir = (
        Path(__file__).resolve().parent.parent
        / "uploads" / f"project_{project.id}" / "music"
    )
    tmp_dir.mkdir(parents=True, exist_ok=True)

    attached = []
    for i, t in enumerate(candidates, start=1):
        try:
            print(f"[music]   [{i}/{len(candidates)}] {t['title'][:40]} ({t['license']})", flush=True)
            local_path = tmp_dir / f"track_{i}.mp3"
            download_track(t, local_path)

            b2_key = f"music/project_{project.id}/track_{i}.mp3"
            _b2_upload(local_path, b2_key)

            attached.append({
                "b2_key": b2_key,
                "title": t["title"],
                "artist": t["artist"],
                "license": t["license"],
                "license_url": t.get("license_url", ""),
                "source": t["source"],
                "page": t.get("page", ""),
                "duration": t.get("duration"),
                "attribution": t.get("attribution", ""),
            })
        except Exception as e:
            print(f"[music]   FAILED track {i}: {e}", flush=True)
            continue

    result["music_candidates"] = attached
    print(f"[music] project {project.id}: {len(attached)} track(s) attached", flush=True)
    return result'''

if anchor not in s:
    print("!! _build_youtube_metadata return anchor not found")
    raise SystemExit(1)
s = s.replace(anchor, music_fn, 1)
print("1/2 _ensure_music_for_project added")

# 2. Modify _rebuild_manifest: call _ensure_music_for_project before entries.append
old_entries = '''        meta = _build_youtube_metadata(db, p)
        entries.append({
            "project_id": p.id,
            "movie_title": p.movie_title,
            "title": meta["suggested_title"],
            "description": meta["suggested_description"],
            "b2_key": b2_key,
            "file_size_bytes": result.get("final_size_bytes"),
            "duration_seconds": result.get("narration_duration"),
            "uploaded_at": b2_uploaded_at,
        })'''

new_entries = '''        # Ensure music candidates exist (search + upload once per project)
        had_music = "music_candidates" in result
        result = _ensure_music_for_project(db, p, job, result)
        if not had_music and result.get("music_candidates"):
            # New music attached — persist to job.result_json
            job.result_json = json.dumps(result)
            db.commit()

        meta = _build_youtube_metadata(db, p)
        entries.append({
            "project_id": p.id,
            "movie_title": p.movie_title,
            "title": meta["suggested_title"],
            "description": meta["suggested_description"],
            "b2_key": b2_key,
            "file_size_bytes": result.get("final_size_bytes"),
            "duration_seconds": result.get("narration_duration"),
            "uploaded_at": b2_uploaded_at,
            "music_candidates": result.get("music_candidates") or [],
        })'''

if old_entries not in s:
    print("!! _rebuild_manifest entries block not found")
    raise SystemExit(1)
s = s.replace(old_entries, new_entries, 1)
print("2/2 _rebuild_manifest now calls _ensure_music_for_project")

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: main.py integrates music into publish flow, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
