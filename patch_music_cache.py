from pathlib import Path
import re

changes = 0

# ============== 1. cloud_storage.py — add object_exists ==============
p1 = Path("backend/app/cloud_storage.py")
s1 = p1.read_text(encoding="utf-8")

if "def object_exists(" in s1:
    print("1/4 cloud_storage.py already has object_exists")
else:
    addition = '''

def object_exists(key: str) -> bool:
    """Return True if an object with this key exists in the bucket."""
    from botocore.exceptions import ClientError
    client = get_client()
    try:
        client.head_object(Bucket=B2_BUCKET_NAME, Key=key)
        return True
    except ClientError as e:
        code = str(e.response.get("Error", {}).get("Code", ""))
        if code in ("404", "NoSuchKey", "NotFound"):
            return False
        raise
'''
    s1 = s1.rstrip() + addition + "\n"
    p1.write_text(s1, encoding="utf-8")
    changes += 1
    print("1/4 cloud_storage.py: object_exists added")


# ============== 2. music.py — add track_cache_key ==============
p2 = Path("backend/app/music.py")
s2 = p2.read_text(encoding="utf-8")

if "def track_cache_key(" in s2:
    print("2/4 music.py already has track_cache_key")
else:
    addition = '''

def track_cache_key(track: dict) -> str:
    """Deterministic B2 cache key for a track.

    Same (title|artist|license) always produces the same key -> safe to reuse
    across projects without re-downloading.
    """
    import hashlib
    basis = f"{track.get('title', '')}|{track.get('artist', '')}|{track.get('license', '')}"
    h = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]
    return f"music/_cache/{h}.mp3"
'''
    s2 = s2.rstrip() + addition + "\n"
    p2.write_text(s2, encoding="utf-8")
    changes += 1
    print("2/4 music.py: track_cache_key added")


# ============== 3. main.py — replace _ensure_music_for_project ==============
p3 = Path("backend/app/main.py")
s3 = p3.read_text(encoding="utf-8")

new_func = '''def _ensure_music_for_project(db: Session, project, job, result: dict) -> dict:
    """Search + download + upload music tracks to SHARED CACHE (music/_cache/).

    Idempotent — skips if music_candidates already exists.
    Cache lookup: same (title|artist|license) hash -> instant reuse, no
    re-download. New tracks -> download + upload to cache.

    Returns updated result dict (must be written back to job.result_json).
    """
    if "music_candidates" in result:
        return result  # already done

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

    from backend.app.music import derive_query, find_music, download_track, track_cache_key
    from backend.app.cloud_storage import upload_file as _b2_upload, object_exists
    from concurrent.futures import ThreadPoolExecutor

    query = derive_query(genres=genres, themes=themes)
    print(f"[music] project {project.id}: searching '{query}'", flush=True)

    try:
        candidates = find_music(query, limit=2)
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

    def _dl_one(idx_and_track):
        i, t = idx_and_track
        try:
            cache_key = track_cache_key(t)
            if object_exists(cache_key):
                print(f"[music]   [{i}/{len(candidates)}] {t['title'][:40]} -> CACHE HIT", flush=True)
                return {
                    "b2_key": cache_key,
                    "title": t["title"],
                    "artist": t["artist"],
                    "license": t["license"],
                    "license_url": t.get("license_url", ""),
                    "source": t["source"],
                    "page": t.get("page", ""),
                    "duration": t.get("duration"),
                    "attribution": t.get("attribution", ""),
                    "order": i,
                }

            print(f"[music]   [{i}/{len(candidates)}] {t['title'][:40]} -> downloading", flush=True)
            local_path = tmp_dir / f"track_{i}.mp3"
            download_track(t, local_path)
            _b2_upload(local_path, cache_key)
            try:
                local_path.unlink()
            except Exception:
                pass

            return {
                "b2_key": cache_key,
                "title": t["title"],
                "artist": t["artist"],
                "license": t["license"],
                "license_url": t.get("license_url", ""),
                "source": t["source"],
                "page": t.get("page", ""),
                "duration": t.get("duration"),
                "attribution": t.get("attribution", ""),
                "order": i,
            }
        except Exception as e:
            print(f"[music]   FAILED track {i}: {e}", flush=True)
            return None

    attached_raw = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for r in pool.map(_dl_one, list(enumerate(candidates, start=1))):
            if r:
                attached_raw.append(r)

    attached_raw.sort(key=lambda x: x["order"])
    for a in attached_raw:
        a.pop("order", None)

    result["music_candidates"] = attached_raw
    print(f"[music] project {project.id}: {len(attached_raw)} track(s) attached", flush=True)
    return result


'''

start = s3.find("def _ensure_music_for_project")
end = s3.find("def _rebuild_manifest")
if start == -1 or end == -1 or end < start:
    print("!! 3/4 _ensure_music_for_project boundaries not found")
    raise SystemExit(1)

s3 = s3[:start] + new_func + s3[end:]
changes += 1
print("3/4 main.py: _ensure_music_for_project replaced with cache-aware version")

# ============== 4. main.py — update storage_cleanup to preserve cache ==============
old_cleanup = '''    deleted = []
    failed = []
    for v in to_delete:
        try:
            delete_file(v["key"])
            deleted.append(v["key"])
        except Exception as e:
            failed.append({"key": v["key"], "error": str(e)})

    # Also clear video_ready status for deleted projects so manifest rebuild skips them
    # (manifest only includes video_ready projects; the local file must exist)
    for key in deleted:
        # key looks like "videos/project_14/final.mp4"
        try:
            pid = int(key.split("/")[1].split("_")[1])
            proj = db.query(Project).filter(Project.id == pid).first()
            if proj and proj.status == "video_ready":
                proj.status = "exported_deleted"  # so manifest skips it
                proj.updated_at = datetime.utcnow()
        except Exception:
            pass
    db.commit()'''

new_cleanup = '''    deleted = []
    failed = []
    deleted_pids = set()
    import shutil

    for v in to_delete:
        try:
            delete_file(v["key"])
            deleted.append(v["key"])
        except Exception as e:
            failed.append({"key": v["key"], "error": str(e)})
            continue

        try:
            pid = int(v["key"].split("/")[1].split("_")[1])
        except Exception:
            continue
        deleted_pids.add(pid)

        # Delete OLD per-project music files (music/project_N/*) — preserves music/_cache/*
        for o in objects:
            if o["key"].startswith(f"music/project_{pid}/"):
                try:
                    delete_file(o["key"])
                    deleted.append(o["key"])
                except Exception as e:
                    failed.append({"key": o["key"], "error": str(e)})

        # Delete local uploads folder (original, narration, sections, final, music)
        local_dir = Path(__file__).resolve().parent.parent / "uploads" / f"project_{pid}"
        if local_dir.exists():
            try:
                shutil.rmtree(local_dir)
                deleted.append(f"local:project_{pid}")
            except Exception as e:
                failed.append({"key": f"local:project_{pid}", "error": str(e)})

    # Mark projects as exported_deleted (so manifest rebuild skips them)
    for pid in deleted_pids:
        proj = db.query(Project).filter(Project.id == pid).first()
        if proj and proj.status == "video_ready":
            proj.status = "exported_deleted"
            proj.updated_at = datetime.utcnow()
    db.commit()'''

if old_cleanup not in s3:
    print("!! 4/4 storage_cleanup anchor not found")
    print("   -- paste the deleted/failed loop from storage_cleanup to help fix --")
    raise SystemExit(1)

s3 = s3.replace(old_cleanup, new_cleanup, 1)
changes += 1
print("4/4 main.py: storage_cleanup deletes per-project music but PRESERVES music/_cache/")

p3.write_text(s3, encoding="utf-8")

# ============== Syntax checks ==============
import py_compile
for path in [p1, p2, p3]:
    try:
        py_compile.compile(str(path), doraise=True)
    except Exception as e:
        print(f"!! SYNTAX ERROR in {path}: {e}")
        raise SystemExit(1)

print(f"\nTotal changes: {changes}")
print("SUCCESS: shared music cache + safe deletion implemented")
