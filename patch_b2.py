"""Patch main.py to add B2 cloud upload + manifest generation."""
from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

# --- 1. Verify anchors exist ---
anchors = {
    "helpers": "def _latest_completed_job(db: Session, project_id: int, step_name: str):",
    "result": '        "video_url": f"/api/projects/{project_id}/download/final",',
    "return": '    return {"project_id": project_id, "status": "video_ready", "result": result}',
}
for name, needle in anchors.items():
    if needle not in s:
        print(f"!!! MISSING ANCHOR: {name}")
        print(f"    Looking for: {needle!r}")
        raise SystemExit(1)
print("All anchors verified.")

# --- 2. Add helpers after _latest_completed_job ---
anchor_block = '''def _latest_completed_job(db: Session, project_id: int, step_name: str):
    return (
        db.query(Job)
        .filter(
            Job.project_id == project_id,
            Job.step_name == step_name,
            Job.status == "completed",
        )
        .order_by(Job.id.desc())
        .first()
    )'''

if anchor_block not in s:
    print("!!! Full _latest_completed_job block not found")
    raise SystemExit(1)

helpers = anchor_block + '''


def _build_youtube_metadata(db: Session, project):
    """Return suggested YouTube title + description for a project."""
    storyline_job = _latest_completed_job(db, project.id, "storyline")
    research_job = _latest_completed_job(db, project.id, "research")
    script_job = _latest_completed_job(db, project.id, "script")

    storyline = json.loads(storyline_job.result_json) if storyline_job and storyline_job.result_json else None
    research = json.loads(research_job.result_json) if research_job and research_job.result_json else None
    script = json.loads(script_job.result_json) if script_job and script_job.result_json else None

    if script and script.get("estimated_total_duration_seconds"):
        mins = round(script["estimated_total_duration_seconds"] / 60)
        title = f"{project.movie_title} \\u2014 Full Movie Recap in {mins} Minutes"
    else:
        title = f"{project.movie_title} \\u2014 Full Movie Recap"
    if len(title) > 100:
        title = title[:100]

    lines = []
    if storyline and storyline.get("logline"):
        lines.append(storyline["logline"])
        lines.append("")
    if research:
        tmdb = research.get("tmdb") or {}
        if tmdb.get("title"):
            meta_line = "\\U0001f3ac " + tmdb["title"]
            if tmdb.get("release_date"):
                meta_line += f" ({tmdb['release_date'][:4]})"
            if tmdb.get("genres"):
                meta_line += " \\u00b7 " + ", ".join(tmdb["genres"])
            lines.append(meta_line)
        if tmdb.get("director"):
            lines.append("Director: " + ", ".join(tmdb["director"]))
        if tmdb.get("cast"):
            cast_names = [c["name"] for c in tmdb["cast"][:5]]
            lines.append("Starring: " + ", ".join(cast_names))
        if tmdb.get("rating"):
            lines.append(f"Rating: {tmdb['rating']}/10")
        lines.append("")
    lines.append("This is an original movie recap narration. All commentary is written in our own words.")
    lines.append("")
    lines.append("#MovieRecap #MovieExplanation #FullMovie")
    return {"suggested_title": title, "suggested_description": "\\n".join(lines)}


def _rebuild_manifest(db: Session) -> dict:
    """Upload any missing final.mp4 to B2 and regenerate manifest.json."""
    from backend.app.cloud_storage import upload_file
    from backend.app.manifest import regenerate_manifest

    projects = db.query(Project).filter(Project.status == "video_ready").all()
    entries = []
    for p in projects:
        job = _latest_completed_job(db, p.id, "video_export")
        if not job or not job.result_json:
            continue
        result = json.loads(job.result_json)

        b2_key = result.get("b2_key")
        b2_uploaded_at = result.get("b2_uploaded_at")

        if not b2_key:
            final_path = (
                Path(__file__).resolve().parent.parent
                / "uploads" / f"project_{p.id}" / "final.mp4"
            )
            if not final_path.exists():
                continue
            b2_key = f"videos/project_{p.id}/final.mp4"
            try:
                upload_file(final_path, b2_key)
                b2_uploaded_at = datetime.utcnow().isoformat()
                result["b2_key"] = b2_key
                result["b2_uploaded_at"] = b2_uploaded_at
                job.result_json = json.dumps(result)
                db.commit()
            except Exception as e:
                print(f"[b2] upload failed for project {p.id}: {e}", flush=True)
                continue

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
        })

    return regenerate_manifest(entries)'''

s = s.replace(anchor_block, helpers, 1)
print("Helpers added.")

# --- 3. Update worker_complete ---
old_complete = '''    result = {
        "final_filename": "final.mp4",
        "final_size_bytes": size,
        "clip_duration": clip_duration,
        "narration_duration": narration_duration,
        "video_url": f"/api/projects/{project_id}/download/final",
    }'''

new_complete = '''    b2_key = None
    b2_uploaded_at = None
    b2_error = None
    try:
        from backend.app.cloud_storage import upload_file as _b2_upload
        b2_key = f"videos/project_{project_id}/final.mp4"
        _b2_upload(final_path, b2_key)
        b2_uploaded_at = datetime.utcnow().isoformat()
    except Exception as e:
        b2_error = str(e)
        print(f"[b2] upload failed for project {project_id}: {e}", flush=True)

    result = {
        "final_filename": "final.mp4",
        "final_size_bytes": size,
        "clip_duration": clip_duration,
        "narration_duration": narration_duration,
        "video_url": f"/api/projects/{project_id}/download/final",
        "b2_key": b2_key,
        "b2_uploaded_at": b2_uploaded_at,
        "b2_error": b2_error,
    }'''

if old_complete not in s:
    print("!!! worker_complete result block not found")
    raise SystemExit(1)
s = s.replace(old_complete, new_complete, 1)
print("worker_complete result block updated.")

# --- 4. Add manifest rebuild after worker_complete commit ---
old_commit = '''    job.status = "completed"
    job.result_json = json.dumps(result)
    job.completed_at = datetime.utcnow()
    project.status = "video_ready"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "video_ready", "result": result}'''

new_commit = old_commit + '''

    if b2_key:
        try:
            _rebuild_manifest(db)
        except Exception as e:
            print(f"[manifest] rebuild failed: {e}", flush=True)'''

if old_commit not in s:
    print("!!! worker_complete commit block not found")
    raise SystemExit(1)
s = s.replace(old_commit, new_commit, 1)
print("worker_complete manifest rebuild added.")

# --- 5. Add manifest refresh endpoint ---
endpoint = '''


@app.post("/api/manifest/refresh")
def manifest_refresh(db: Session = Depends(get_db)):
    """Upload any missing videos to B2 and regenerate manifest.json with fresh URLs."""
    try:
        manifest = _rebuild_manifest(db)
    except Exception as e:
        raise HTTPException(500, f"Manifest refresh failed: {e}")
    return {
        "status": "refreshed",
        "count": manifest["count"],
        "generated_at": manifest["generated_at"],
        "videos": [
            {"project_id": v["project_id"], "title": v["title"]}
            for v in manifest["videos"]
        ],
    }'''

if "/api/manifest/refresh" not in s:
    s = s + endpoint
    print("manifest refresh endpoint added.")
else:
    print("manifest refresh endpoint already exists - skipping.")

# --- 6. Write back ---
p.write_text(s, encoding="utf-8")
print("SUCCESS: main.py patched.")

# --- 7. Syntax check ---
import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED.")
except py_compile.PyCompileError as e:
    print(f"!!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
