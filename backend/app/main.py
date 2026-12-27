import json
import asyncio
from contextlib import asynccontextmanager
import subprocess
import os
import sys
from datetime import datetime, date
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from backend.app.comparison import compare_sources
from backend.app.database import Job, Project, SessionLocal, get_db, init_db
from backend.app.gemini_analysis import analyze_video
from backend.app.research import research_movie
from backend.app.schemas import ProjectCreate, ProjectOut, TTSRequest
from backend.app.script_generator import generate_script, validate_and_fix_script
from backend.app.storyline import build_storyline
from backend.app.tts import generate_audio, generate_sections_audio, get_voices_cached
from backend.app.uploads import list_project_files, save_upload

try:
    import edge_tts  # noqa: F401
    EDGE_TTS_AVAILABLE = True
except ImportError:
    EDGE_TTS_AVAILABLE = False

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

@asynccontextmanager
async def app_lifespan(app):
    """Start pipeline manager on startup, cancel on shutdown."""
    # Reset any stale pipeline_stage from a crashed previous run
    try:
        with SessionLocal() as db:
            db.query(Project).filter(Project.pipeline_stage.isnot(None)).update(
                {Project.pipeline_stage: None}
            )
            db.commit()
    except Exception as e:
        print(f"[pipeline] startup reset error: {e}", flush=True)

    from backend.app.pipeline import pipeline_manager
    task = asyncio.create_task(pipeline_manager())
    print("[pipeline] lifespan started", flush=True)
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        print("[pipeline] lifespan stopped", flush=True)


app = FastAPI(lifespan=app_lifespan, title="Movie Recap Studio API", version="1.3.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

init_db()


@app.get("/")
def root():
    return {"message": "Movie Recap Studio API is running"}


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": "1.3.0",
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "gemini_model": os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
        "tmdb_configured": bool(os.getenv("TMDB_API_KEY", "").strip()),
        "omdb_configured": bool(os.getenv("OMDB_API_KEY", "").strip()),
        "edge_tts_available": EDGE_TTS_AVAILABLE,
    }


@app.post("/api/projects", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    if not payload.movie_title.strip():
        raise HTTPException(400, "movie_title is required")
    project = Project(movie_title=payload.movie_title.strip(), status="created")
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@app.get("/api/projects", response_model=List[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    return db.query(Project).order_by(Project.created_at.desc()).all()


@app.get("/api/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@app.post("/api/projects/{project_id}/upload")
async def upload_clip(
    project_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    try:
        saved_path, size = save_upload(project_id, file.filename or "upload.bin", file.file)
    except ValueError as e:
        raise HTTPException(400, str(e))

    job = Job(
        project_id=project_id,
        step_name="upload",
        status="completed",
        result_json=json.dumps({
            "original_filename": file.filename,
            "saved_as": saved_path.name,
            "size_bytes": size,
        }),
        started_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
    )
    db.add(job)
    project.status = "uploaded"
    project.updated_at = datetime.utcnow()
    db.commit()

    return {
        "project_id": project_id,
        "filename": file.filename,
        "saved_as": saved_path.name,
        "size_bytes": size,
        "status": "uploaded",
    }


@app.get("/api/projects/{project_id}/files")
def get_project_files(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")
    return {"project_id": project_id, "files": list_project_files(project_id)}


def _daily_gemini_call_count(db: Session) -> int:
    today = datetime.utcnow().date()
    return (
        db.query(func.count(Job.id))
        .filter(Job.step_name.in_(["gemini_analysis", "comparison", "storyline", "script"]))
        .filter(func.date(Job.started_at) == today.isoformat())
        .scalar()
        or 0
    )


def _daily_tts_count(db: Session) -> int:
    today = datetime.utcnow().date()
    return (
        db.query(func.count(Job.id))
        .filter(Job.step_name == "tts")
        .filter(func.date(Job.started_at) == today.isoformat())
        .scalar()
        or 0
    )


def _latest_completed_job(db: Session, project_id: int, step_name: str):
    return (
        db.query(Job)
        .filter(
            Job.project_id == project_id,
            Job.step_name == step_name,
            Job.status == "completed",
        )
        .order_by(Job.id.desc())
        .first()
    )


def _build_youtube_metadata(db: Session, project):
    """Return suggested YouTube title + description for a project."""
    storyline_job = _latest_completed_job(db, project.id, "storyline")
    research_job = _latest_completed_job(db, project.id, "research")
    script_job = _latest_completed_job(db, project.id, "script")

    storyline = json.loads(storyline_job.result_json) if storyline_job and storyline_job.result_json else None
    research = json.loads(research_job.result_json) if research_job and research_job.result_json else None
    script = json.loads(script_job.result_json) if script_job and script_job.result_json else None

    # Simple title — just the movie name + "Full Movie Recap"
    # (no "in X Minutes" — the clip length doesn't need to be advertised)
    title = f"{project.movie_title} \u2014 Full Movie Recap"
    if len(title) > 100:
        title = title[:100]

    lines = []
    if storyline and storyline.get("logline"):
        lines.append(storyline["logline"])
        lines.append("")
    if research:
        tmdb = research.get("tmdb") or {}
        if tmdb.get("title"):
            meta_line = "\U0001f3ac " + tmdb["title"]
            if tmdb.get("release_date"):
                meta_line += f" ({tmdb['release_date'][:4]})"
            if tmdb.get("genres"):
                meta_line += " \u00b7 " + ", ".join(tmdb["genres"])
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
    return {"suggested_title": title, "suggested_description": "\n".join(lines)}


def _ensure_music_for_project(db: Session, project, job, result: dict) -> dict:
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
    from backend.app.music_history import record_use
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
                record_use(cache_key, project.id)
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
            record_use(cache_key, project.id)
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


def _script_has_section_timing(script_data: dict) -> bool:
    """Return True if the script has per-section timing info (B1-exact mode)."""
    sections = script_data.get("sections") or []
    return any((s.get("target_duration_seconds") or 0) > 0 for s in sections)


def _concat_sections_to_mp3(section_results: list, output_path: Path):
    """Concatenate section MP3s into one file for preview (no padding)."""
    if not section_results:
        return
    if len(section_results) == 1:
        import shutil
        shutil.copy(section_results[0]["path"], str(output_path))
        return

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for sec in section_results:
        cmd += ["-i", sec["path"]]
    inputs = "".join(f"[{i}:a]" for i in range(len(section_results)))
    filter_str = f"{inputs}concat=n={len(section_results)}:v=0:a=1[out]"
    cmd += ["-filter_complex", filter_str, "-map", "[out]", str(output_path)]

    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg concat failed: {r.stderr[-500:]}")


def _rebuild_manifest(db: Session) -> dict:
    """Upload any missing final.mp4 to B2 and regenerate manifest.json."""
    from backend.app.cloud_storage import upload_file
    from backend.app.manifest import regenerate_manifest

    projects = db.query(Project).filter(Project.status.in_(("video_ready", "published"))).all()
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

        # Ensure music candidates exist (search + upload once per project)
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
        })

    return regenerate_manifest(entries)


@app.post("/api/projects/{project_id}/analyze")
def analyze_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    folder = Path(__file__).resolve().parent.parent / "uploads" / f"project_{project_id}"
    video_path = None
    for ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
        candidate = folder / f"original{ext}"
        if candidate.exists():
            video_path = candidate
            break

    if video_path is None:
        raise HTTPException(400, "No uploaded clip found. Upload one first.")

    max_calls = int(os.getenv("MAX_GEMINI_CALLS_PER_DAY", "20"))
    used = _daily_gemini_call_count(db)
    if used >= max_calls:
        raise HTTPException(
            429,
            f"Daily Gemini API limit reached ({used}/{max_calls}). Try again tomorrow.",
        )

    job = Job(
        project_id=project_id,
        step_name="gemini_analysis",
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(job)
    project.status = "analyzing"
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    try:
        analysis = analyze_video(video_path)
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()
        project.status = "failed"
        project.error_message = str(e)
        project.updated_at = datetime.utcnow()
        db.commit()
        msg = str(e)
        if "503" in msg or "unavailable" in msg.lower():
            raise HTTPException(503, "Gemini is temporarily overloaded. Please try again in a minute.")
        if "429" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():
            raise HTTPException(
                429,
                "Your Gemini API usage limit has been reached. "
                "Please try again when your quota resets.",
            )
        raise HTTPException(500, f"Gemini analysis failed: {msg}")

    job.status = "completed"
    job.result_json = json.dumps(analysis)
    job.completed_at = datetime.utcnow()
    project.status = "analyzed"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "analyzed", "analysis": analysis}


@app.get("/api/projects/{project_id}/analysis")
def get_analysis(project_id: int, db: Session = Depends(get_db)):
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "gemini_analysis")
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(404, "No analysis yet for this project")
    return {
        "project_id": project_id,
        "status": job.status,
        "error": job.error_message,
        "analysis": json.loads(job.result_json) if job.result_json else None,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@app.post("/api/projects/{project_id}/research")
def research_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    job = Job(
        project_id=project_id,
        step_name="research",
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(job)
    project.status = "researching"
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    try:
        research = research_movie(project.movie_title)
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()
        project.status = "failed"
        project.error_message = str(e)
        project.updated_at = datetime.utcnow()
        db.commit()
        raise HTTPException(500, f"Research failed: {e}")

    job.status = "completed"
    job.result_json = json.dumps(research)
    job.completed_at = datetime.utcnow()
    project.status = "researched"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "researched", "research": research}


@app.get("/api/projects/{project_id}/research")
def get_research(project_id: int, db: Session = Depends(get_db)):
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "research")
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(404, "No research yet for this project")
    return {
        "project_id": project_id,
        "status": job.status,
        "error": job.error_message,
        "research": json.loads(job.result_json) if job.result_json else None,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@app.post("/api/projects/{project_id}/compare")
def compare_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    analysis_job = _latest_completed_job(db, project_id, "gemini_analysis")
    if not analysis_job or not analysis_job.result_json:
        raise HTTPException(400, "No completed analysis. Run analysis first.")

    research_job = _latest_completed_job(db, project_id, "research")
    if not research_job or not research_job.result_json:
        raise HTTPException(400, "No completed research. Run research first.")

    max_calls = int(os.getenv("MAX_GEMINI_CALLS_PER_DAY", "20"))
    used = _daily_gemini_call_count(db)
    if used >= max_calls:
        raise HTTPException(
            429,
            f"Daily Gemini API limit reached ({used}/{max_calls}). Try again tomorrow.",
        )

    analysis = json.loads(analysis_job.result_json)
    research = json.loads(research_job.result_json)

    job = Job(
        project_id=project_id,
        step_name="comparison",
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(job)
    project.status = "comparing"
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    try:
        report = compare_sources(analysis, research)
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()
        project.status = "failed"
        project.error_message = str(e)
        project.updated_at = datetime.utcnow()
        db.commit()
        msg = str(e)
        if "503" in msg or "unavailable" in msg.lower():
            raise HTTPException(503, "Gemini is temporarily overloaded. Please try again in a minute.")
        if "429" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():
            raise HTTPException(429, "Your Gemini API usage limit has been reached.")
        raise HTTPException(500, f"Comparison failed: {msg}")

    job.status = "completed"
    job.result_json = json.dumps(report)
    job.completed_at = datetime.utcnow()
    project.status = "compared"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "compared", "comparison": report}


@app.get("/api/projects/{project_id}/comparison")
def get_comparison(project_id: int, db: Session = Depends(get_db)):
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "comparison")
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(404, "No comparison yet for this project")
    return {
        "project_id": project_id,
        "status": job.status,
        "error": job.error_message,
        "comparison": json.loads(job.result_json) if job.result_json else None,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@app.post("/api/projects/{project_id}/storyline")
def storyline_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    analysis_job = _latest_completed_job(db, project_id, "gemini_analysis")
    research_job = _latest_completed_job(db, project_id, "research")
    comparison_job = _latest_completed_job(db, project_id, "comparison")

    if not analysis_job or not analysis_job.result_json:
        raise HTTPException(400, "No completed analysis. Run analysis first.")
    if not research_job or not research_job.result_json:
        raise HTTPException(400, "No completed research. Run research first.")
    if not comparison_job or not comparison_job.result_json:
        raise HTTPException(400, "No completed comparison. Run comparison first.")

    max_calls = int(os.getenv("MAX_GEMINI_CALLS_PER_DAY", "20"))
    used = _daily_gemini_call_count(db)
    if used >= max_calls:
        raise HTTPException(
            429,
            f"Daily Gemini API limit reached ({used}/{max_calls}). Try again tomorrow.",
        )

    analysis = json.loads(analysis_job.result_json)
    research = json.loads(research_job.result_json)
    comparison = json.loads(comparison_job.result_json)

    job = Job(
        project_id=project_id,
        step_name="storyline",
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(job)
    project.status = "building_storyline"
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    try:
        storyline = build_storyline(analysis, research, comparison, project.movie_title)
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()
        project.status = "failed"
        project.error_message = str(e)
        project.updated_at = datetime.utcnow()
        db.commit()
        msg = str(e)
        if "503" in msg or "unavailable" in msg.lower():
            raise HTTPException(503, "Gemini is temporarily overloaded. Please try again in a minute.")
        if "429" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():
            raise HTTPException(429, "Your Gemini API usage limit has been reached.")
        raise HTTPException(500, f"Storyline failed: {msg}")

    job.status = "completed"
    job.result_json = json.dumps(storyline)
    job.completed_at = datetime.utcnow()
    project.status = "storyline_ready"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "storyline_ready", "storyline": storyline}


@app.get("/api/projects/{project_id}/storyline")
def get_storyline(project_id: int, db: Session = Depends(get_db)):
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "storyline")
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(404, "No storyline yet for this project")
    return {
        "project_id": project_id,
        "status": job.status,
        "error": job.error_message,
        "storyline": json.loads(job.result_json) if job.result_json else None,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@app.post("/api/projects/{project_id}/script")
def script_project(project_id: int, mode: str = "full_movie", wpm: float = None, target_words: float = None, working_target: float = None, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    storyline_job = _latest_completed_job(db, project_id, "storyline")
    if not storyline_job or not storyline_job.result_json:
        raise HTTPException(400, "No completed storyline. Build storyline first.")

    if mode not in ("full_movie", "clip_synced"):
        raise HTTPException(400, f"Unknown mode '{mode}'. Use 'full_movie' or 'clip_synced'.")

    # Resolve target_words: explicit param > saved setting > default 550
    from backend.app.settings_store import get_setting
    if target_words is None:
        target_words = float(get_setting("script_target_words", 550))
    target_words = max(100, min(2000, float(target_words)))

    # Resolve working_target: explicit param > saved setting > same as target_words
    if working_target is None:
        working_target = float(get_setting("script_working_target", 0))
    if not working_target or working_target <= 0:
        working_target = target_words
    working_target = max(100, min(2000, float(working_target)))

    # Resolve wpm: explicit param > saved setting > default 2.8
    # (target_words overrides wpm if clip_duration is known — see below)
    if wpm is None:
        wpm = float(get_setting("script_wpm", 2.8))
    wpm = max(1.5, min(5.0, float(wpm)))  # clamp between 1.5 and 5.0

    analysis = None
    if mode == "clip_synced":
        analysis_job = _latest_completed_job(db, project_id, "gemini_analysis")
        if not analysis_job or not analysis_job.result_json:
            raise HTTPException(
                400,
                "clip_synced mode requires a completed Gemini clip analysis. "
                "Run analysis first, or use mode=full_movie.",
            )
        analysis = json.loads(analysis_job.result_json)

    max_calls = int(os.getenv("MAX_GEMINI_CALLS_PER_DAY", "20"))
    used = _daily_gemini_call_count(db)
    if used >= max_calls:
        raise HTTPException(
            429,
            f"Daily Gemini API limit reached ({used}/{max_calls}). Try again tomorrow.",
        )

    storyline = json.loads(storyline_job.result_json)

    job = Job(
        project_id=project_id,
        step_name="script",
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(job)
    project.status = "scripting"
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    # Measure the real clip duration with ffprobe (authoritative — analysis
    # timestamps can be wrong, ffprobe is not)
    clip_duration = None
    try:
        uploads_dir = Path(__file__).resolve().parent.parent / "uploads" / f"project_{project_id}"
        for ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            candidate = uploads_dir / f"original{ext}"
            if candidate.exists():
                clip_duration = _ffprobe_duration(candidate)
                print(f"[script] ffprobe clip duration: {clip_duration:.2f}s", flush=True)
                break
    except Exception as e:
        print(f"[script] ffprobe failed: {e} — falling back to analysis-based duration", flush=True)
        clip_duration = None

    # Compute wpm from working_target if clip_duration is known (clip_synced only)
    if mode == "clip_synced" and clip_duration and clip_duration > 0 and working_target:
        computed_wpm = working_target / clip_duration
        computed_wpm = max(1.5, min(5.0, computed_wpm))
        print(f"[script] target_words={target_words}, working_target={working_target}, clip={clip_duration:.1f}s → wpm={computed_wpm:.2f}", flush=True)
        wpm = computed_wpm

    try:
        if mode == "clip_synced":
            script = generate_script(
                storyline,
                analysis=analysis,
                mode="clip_synced",
                clip_duration=clip_duration,
                wpm=wpm,
            )
        else:
            script = generate_script(storyline, mode="full_movie")
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()
        project.status = "failed"
        project.error_message = str(e)
        project.updated_at = datetime.utcnow()
        db.commit()
        msg = str(e)
        if "503" in msg or "unavailable" in msg.lower():
            raise HTTPException(503, "Gemini is temporarily overloaded. Please try again in a minute.")
        if "429" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():
            raise HTTPException(429, "Your Gemini API usage limit has been reached.")
        raise HTTPException(500, f"Script failed: {msg}")

    # Validate section word counts + auto-fix with Gemini if needed (clip_synced only)
    if mode == "clip_synced" and isinstance(script, dict):
        try:
            script, validation = validate_and_fix_script(script, max_retries=1, wpm=wpm)
            script["validation"] = validation
            print(f"[script] validation: bad {validation['bad_initially']} -> "
                  f"bad_after {validation['bad_after']} after {validation['retries']} retry",
                  flush=True)
        except Exception as e:
            print(f"[script] validation error (non-fatal): {e}", flush=True)
            script["validation"] = {"error": str(e)}

    job.status = "completed"
    # Auto-adjust loop v3: up to 2 full runs, each up to 5 attempts
    if mode == "clip_synced" and isinstance(script, dict) and target_words and clip_duration and clip_duration > 0:
        actual_words = len((script.get("full_script") or "").split())
        initial_working = working_target
        initial_wpm = wpm

        g_best_script = script
        g_best_words = actual_words
        g_best_diff = abs(actual_words - target_words)
        g_best_working = working_target
        g_best_wpm = wpm
        g_attempts = []

        MAX_RUNS = 2
        MAX_ATTEMPTS_PER_RUN = 5

        for run_num in range(1, MAX_RUNS + 1):
            if run_num > 1:
                if g_best_diff <= 10:
                    break
                print(f"[script] === FULL RERUN {run_num}/{MAX_RUNS} (previous best: {g_best_words} words, off by {g_best_diff}) ===", flush=True)
                working_target = initial_working
                wpm = initial_wpm
                try:
                    script = generate_script(
                        storyline, analysis=analysis, mode="clip_synced",
                        clip_duration=clip_duration, wpm=wpm,
                    )
                    script, validation = validate_and_fix_script(script, max_retries=1, wpm=wpm)
                    script["validation"] = validation
                except Exception as e:
                    print(f"[script] rerun {run_num} failed: {e}", flush=True)
                    break
                actual_words = len((script.get("full_script") or "").split())

            r_best_script = script
            r_best_words = actual_words
            r_best_diff = abs(actual_words - target_words)
            r_best_working = working_target
            r_best_wpm = wpm
            r_attempts = [{
                "run": run_num,
                "attempt": 1,
                "working_target": round(working_target, 1),
                "wpm": round(wpm, 3),
                "actual_words": actual_words,
                "target_words": target_words,
                "diff": r_best_diff,
            }]
            print(f"[script] run {run_num} attempt 1: working={int(working_target)} (wpm={wpm:.2f}) -> {actual_words} words (desired: {int(target_words)}, off by {r_best_diff})", flush=True)

            attempt_num = 1
            while attempt_num < MAX_ATTEMPTS_PER_RUN:
                if r_best_diff <= 10:
                    print(f"[script] run {run_num}: OK - within +-10 ({r_best_diff} off)", flush=True)
                    break
                if actual_words <= 0:
                    break

                new_working = working_target * (target_words / actual_words)
                new_working = max(100, min(2000, new_working))
                max_step = working_target * 0.15
                if new_working > working_target + max_step:
                    new_working = working_target + max_step
                elif new_working < working_target - max_step:
                    new_working = working_target - max_step
                new_working = int(round(new_working))

                new_wpm = new_working / clip_duration
                new_wpm = max(1.5, min(5.0, new_wpm))

                print(f"[script] run {run_num} adjusting: {int(working_target)} -> {new_working} (off by {abs(actual_words - int(target_words))}, new wpm={new_wpm:.2f})", flush=True)
                working_target = new_working
                wpm = new_wpm
                attempt_num += 1

                try:
                    script = generate_script(
                        storyline, analysis=analysis, mode="clip_synced",
                        clip_duration=clip_duration, wpm=wpm,
                    )
                    script, validation = validate_and_fix_script(script, max_retries=1, wpm=wpm)
                    script["validation"] = validation
                except Exception as e:
                    print(f"[script] run {run_num} attempt {attempt_num} failed: {e}", flush=True)
                    break

                actual_words = len((script.get("full_script") or "").split())
                new_diff = abs(actual_words - target_words)

                r_attempts.append({
                    "run": run_num,
                    "attempt": attempt_num,
                    "working_target": round(working_target, 1),
                    "wpm": round(wpm, 3),
                    "actual_words": actual_words,
                    "target_words": target_words,
                    "diff": new_diff,
                })

                if new_diff < r_best_diff:
                    r_best_script = script
                    r_best_words = actual_words
                    r_best_diff = new_diff
                    r_best_working = working_target
                    r_best_wpm = wpm
                    print(f"[script] run {run_num} attempt {attempt_num}: {actual_words} words << NEW RUN BEST (off by {new_diff})", flush=True)
                else:
                    print(f"[script] run {run_num} attempt {attempt_num}: {actual_words} words (off by {new_diff})", flush=True)

            if r_best_diff < g_best_diff:
                g_best_script = r_best_script
                g_best_words = r_best_words
                g_best_diff = r_best_diff
                g_best_working = r_best_working
                g_best_wpm = r_best_wpm
            g_attempts.extend(r_attempts)

            if g_best_diff <= 10:
                break

        script = g_best_script
        actual_words = g_best_words
        script["total_words"] = actual_words
        script["target_words"] = target_words
        script["working_target_final"] = round(g_best_working, 1)
        script["word_count_attempts"] = g_attempts
        script["word_count_matched"] = g_best_diff <= 10

        if g_best_diff > 10:
            print(f"[script] NOTE: after {MAX_RUNS} runs, best was {actual_words} words (off by {g_best_diff}). Returning best.", flush=True)
        else:
            print(f"[script] SUCCESS: {actual_words} words (off by {g_best_diff})", flush=True)

    if isinstance(script, dict):
        script["mode"] = mode
    job.result_json = json.dumps(script)
    job.completed_at = datetime.utcnow()
    project.status = "script_ready"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "script_ready", "script": script}


@app.get("/api/projects/{project_id}/script")
def get_script(project_id: int, db: Session = Depends(get_db)):
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "script")
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(404, "No script yet for this project")
    return {
        "project_id": project_id,
        "status": job.status,
        "error": job.error_message,
        "script": json.loads(job.result_json) if job.result_json else None,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@app.put("/api/projects/{project_id}/script")
def update_script(project_id: int, payload: dict, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    new_text = (payload.get("full_script") or "").strip()
    if not new_text:
        raise HTTPException(400, "full_script is required and cannot be empty")

    job = _latest_completed_job(db, project_id, "script")
    if not job or not job.result_json:
        raise HTTPException(400, "No completed script yet. Generate one first.")

    data = json.loads(job.result_json)
    data["full_script"] = new_text
    job.result_json = json.dumps(data)
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "updated"}


# ---------- Text-to-speech (Edge TTS) ----------

@app.get("/api/tts/voices")
def tts_voices():
    """List available English Edge TTS voices."""
    if not EDGE_TTS_AVAILABLE:
        raise HTTPException(500, "edge-tts is not installed on the server")
    try:
        voices = get_voices_cached("en")
    except Exception as e:
        raise HTTPException(500, f"Could not fetch voices: {e}")
    return {"voices": voices}


@app.post("/api/projects/{project_id}/tts")
def tts_project(project_id: int, payload: TTSRequest, db: Session = Depends(get_db)):
    """Generate narration audio from the latest script using Edge TTS.

    Two modes:
      - 'sections' (B1-exact): if the script has per-section timing info,
        generate one MP3 per section + a concatenated preview.
      - 'single': fall back to one continuous MP3 (full_movie or older scripts).
    """
    if not EDGE_TTS_AVAILABLE:
        raise HTTPException(500, "edge-tts is not installed on the server")

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    script_job = _latest_completed_job(db, project_id, "script")
    if not script_job or not script_job.result_json:
        raise HTTPException(400, "No completed script. Generate script first.")

    script_data = json.loads(script_job.result_json)
    text = (script_data.get("full_script") or "").strip()
    if not text:
        raise HTTPException(400, "Script is empty.")

    sections_have_timing = _script_has_section_timing(script_data)

    job = Job(
        project_id=project_id,
        step_name="tts",
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(job)
    project.status = "tts_processing"
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    project_dir = Path(__file__).resolve().parent.parent / "uploads" / f"project_{project_id}"
    narration_path = project_dir / "narration.mp3"

    try:
        if sections_have_timing:
            # ---- B1-exact section mode ----
            sections_dir = project_dir / "sections"
            section_results = generate_sections_audio(
                script_data.get("sections", []),
                payload.voice,
                payload.rate,
                payload.pitch,
                sections_dir,
            )

            # Concatenate section MP3s into narration.mp3 for preview
            try:
                _concat_sections_to_mp3(section_results, narration_path)
            except Exception as e:
                print(f"[tts] preview concat failed: {e}", flush=True)

            audio_size = narration_path.stat().st_size if narration_path.exists() else 0

            result = {
                "mode": "sections",
                "voice": payload.voice,
                "rate": payload.rate,
                "pitch": payload.pitch,
                "text_length": len(text),
                "audio_filename": narration_path.name,
                "audio_size_bytes": audio_size,
                "audio_url": f"/api/projects/{project_id}/tts/audio",
                "sections": [
                    {
                        "order": sec["order"],
                        "filename": sec["filename"],
                        "target_start_seconds": sec["target_start_seconds"],
                        "target_duration_seconds": sec["target_duration_seconds"],
                        "actual_duration_seconds": sec["actual_duration_seconds"],
                        "text_length": sec["text_length"],
                        "heading": sec.get("heading", ""),
                    }
                    for sec in section_results
                ],
            }
        else:
            # ---- Single-file mode (legacy / full_movie) ----
            generate_audio(text, payload.voice, payload.rate, payload.pitch, narration_path)
            audio_size = narration_path.stat().st_size
            result = {
                "mode": "single",
                "voice": payload.voice,
                "rate": payload.rate,
                "pitch": payload.pitch,
                "text_length": len(text),
                "audio_filename": narration_path.name,
                "audio_size_bytes": audio_size,
                "audio_url": f"/api/projects/{project_id}/tts/audio",
            }
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()
        project.status = "failed"
        project.error_message = str(e)
        project.updated_at = datetime.utcnow()
        db.commit()
        raise HTTPException(500, f"TTS failed: {e}")

    job.status = "completed"
    job.result_json = json.dumps(result)
    job.completed_at = datetime.utcnow()
    project.status = "tts_ready"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {
        "project_id": project_id,
        "status": "tts_ready",
        "tts": result,
        "daily_tts_generations": _daily_tts_count(db),
    }

@app.get("/api/projects/{project_id}/tts")
def get_tts(project_id: int, db: Session = Depends(get_db)):
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "tts")
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(404, "No TTS yet for this project")
    return {
        "project_id": project_id,
        "status": job.status,
        "error": job.error_message,
        "tts": json.loads(job.result_json) if job.result_json else None,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@app.get("/api/projects/{project_id}/tts/audio")
def get_tts_audio(project_id: int, db: Session = Depends(get_db)):
    """Serve the generated MP3 file."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    audio_path = (
        Path(__file__).resolve().parent.parent
        / "uploads" / f"project_{project_id}" / "narration.mp3"
    )
    if not audio_path.exists():
        raise HTTPException(404, "No audio file yet. Generate TTS first.")

    return FileResponse(audio_path, media_type="audio/mpeg", filename=f"narration-project-{project_id}.mp3")


# ---------- Download endpoints (for the local worker) ----------

@app.get("/api/projects/{project_id}/download/clip")
def download_clip(project_id: int, db: Session = Depends(get_db)):
    """Serve the uploaded movie clip for local download."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    folder = Path(__file__).resolve().parent.parent / "uploads" / f"project_{project_id}"
    for ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
        candidate = folder / f"original{ext}"
        if candidate.exists():
            return FileResponse(candidate, media_type="video/mp4", filename=f"clip-project-{project_id}{ext}")
    raise HTTPException(404, "No clip uploaded for this project")


@app.get("/api/projects/{project_id}/download/narration")
def download_narration(project_id: int, db: Session = Depends(get_db)):
    """Serve the narration MP3 for local download."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    path = (
        Path(__file__).resolve().parent.parent
        / "uploads" / f"project_{project_id}" / "narration.mp3"
    )
    if not path.exists():
        raise HTTPException(404, "No narration generated for this project")
    return FileResponse(path, media_type="audio/mpeg", filename=f"narration-project-{project_id}.mp3")


# ---------- Video processing worker endpoints ----------

@app.post("/api/projects/{project_id}/video")
def trigger_video_export(project_id: int, db: Session = Depends(get_db)):
    """Queue a project for local video processing by the worker."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    tts_job = _latest_completed_job(db, project_id, "tts")
    if not tts_job or not tts_job.result_json:
        raise HTTPException(400, "No completed TTS. Generate narration first.")

    folder = Path(__file__).resolve().parent.parent / "uploads" / f"project_{project_id}"
    clip_found = any(
        (folder / f"original{ext}").exists()
        for ext in (".mp4", ".mov", ".avi", ".mkv", ".webm")
    )
    if not clip_found:
        raise HTTPException(400, "No clip uploaded.")

    existing = db.query(Job).filter(
        Job.project_id == project_id,
        Job.step_name == "video_export",
        Job.status.in_(["pending", "processing"]),
    ).first()
    if existing:
        return {
            "project_id": project_id,
            "job_id": existing.id,
            "status": existing.status,
            "message": "A video export job is already queued or running.",
        }

    job = Job(
        project_id=project_id,
        step_name="video_export",
        status="pending",
    )
    db.add(job)
    project.status = "queued_for_export"
    project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(job)

    return {
        "project_id": project_id,
        "job_id": job.id,
        "status": "pending",
        "message": "Job queued. The local worker will pick it up within a few seconds.",
    }


@app.get("/api/worker/next-job")
def worker_next_job(db: Session = Depends(get_db)):
    """Return the next pending video_export job. 204 if none available."""
    job = (
        db.query(Job)
        .filter(Job.step_name == "video_export", Job.status == "pending")
        .order_by(Job.id)
        .first()
    )
    if not job:
        return Response(status_code=204)

    job.status = "processing"
    job.started_at = datetime.utcnow()
    project = db.query(Project).filter(Project.id == job.project_id).first()
    if project:
        project.status = "video_processing"
        project.updated_at = datetime.utcnow()
    db.commit()

    return {
        "job_id": job.id,
        "project_id": job.project_id,
        "movie_title": project.movie_title if project else "",
    }


@app.post("/api/projects/{project_id}/worker/complete")
async def worker_complete(
    project_id: int,
    file: UploadFile = File(...),
    clip_duration: float = Form(0),
    narration_duration: float = Form(0),
    db: Session = Depends(get_db),
):
    """Worker uploads the final video and reports success."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    job = (
        db.query(Job)
        .filter(
            Job.project_id == project_id,
            Job.step_name == "video_export",
            Job.status == "processing",
        )
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(400, "No processing job found for this project")

    folder = Path(__file__).resolve().parent.parent / "uploads" / f"project_{project_id}"
    folder.mkdir(parents=True, exist_ok=True)
    final_path = folder / "final.mp4"

    size = 0
    with open(final_path, "wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            f.write(chunk)

    b2_key = None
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
    }

    job.status = "completed"
    job.result_json = json.dumps(result)
    job.completed_at = datetime.utcnow()
    project.status = "video_ready"
    project.error_message = None
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "video_ready", "result": result}

    if b2_key:
        try:
            _rebuild_manifest(db)
        except Exception as e:
            print(f"[manifest] rebuild failed: {e}", flush=True)


@app.post("/api/projects/{project_id}/worker/fail")
def worker_fail(project_id: int, payload: dict, db: Session = Depends(get_db)):
    """Worker reports a failure."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    job = (
        db.query(Job)
        .filter(
            Job.project_id == project_id,
            Job.step_name == "video_export",
            Job.status == "processing",
        )
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(400, "No processing job found for this project")

    error = payload.get("error", "Unknown error")
    job.status = "failed"
    job.error_message = error
    job.completed_at = datetime.utcnow()
    project.status = "failed"
    project.error_message = error
    project.updated_at = datetime.utcnow()
    db.commit()

    return {"project_id": project_id, "status": "failed"}


@app.get("/api/projects/{project_id}/video")
def get_video_status(project_id: int, db: Session = Depends(get_db)):
    """Return status of the latest video_export job."""
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "video_export")
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(404, "No video export job yet for this project")
    return {
        "project_id": project_id,
        "status": job.status,
        "error": job.error_message,
        "result": json.loads(job.result_json) if job.result_json else None,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@app.get("/api/projects/{project_id}/download/final")
def download_final(project_id: int, db: Session = Depends(get_db)):
    """Serve the final video."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    path = (
        Path(__file__).resolve().parent.parent
        / "uploads" / f"project_{project_id}" / "final.mp4"
    )
    if not path.exists():
        raise HTTPException(404, "No final video yet. Run the worker first.")
    return FileResponse(path, media_type="video/mp4", filename=f"final-project-{project_id}.mp4")


# ---------- Settings / usage summary ----------

@app.get("/api/settings/summary")
def settings_summary(db: Session = Depends(get_db)):
    """Return API configuration status, daily usage, and storage stats."""
    today = datetime.utcnow().date()
    tomorrow = date.fromordinal(today.toordinal() + 1)

    gemini_today = (
        db.query(func.count(Job.id))
        .filter(Job.step_name.in_(["gemini_analysis", "comparison", "storyline", "script"]))
        .filter(func.date(Job.started_at) == today.isoformat())
        .scalar()
        or 0
    )

    # Storage usage
    uploads_root = Path(__file__).resolve().parent.parent / "uploads"
    project_folders = []
    total_bytes = 0
    if uploads_root.exists():
        for p in sorted(uploads_root.iterdir()):
            if not p.is_dir():
                continue
            folder_bytes = sum(f.stat().st_size for f in p.iterdir() if f.is_file())
            folder_files = [f.name for f in p.iterdir() if f.is_file()]
            total_bytes += folder_bytes
            project_folders.append({
                "project_folder": p.name,
                "size_bytes": folder_bytes,
                "files": folder_files,
            })

    # Count projects by status
    total_projects = db.query(func.count(Project.id)).scalar() or 0

    # Recent jobs (last 10)
    recent_jobs = (
        db.query(Job)
        .order_by(Job.id.desc())
        .limit(10)
        .all()
    )
    recent = [
        {
            "job_id": j.id,
            "project_id": j.project_id,
            "step": j.step_name,
            "status": j.status,
            "started_at": j.started_at.isoformat() if j.started_at else None,
            "completed_at": j.completed_at.isoformat() if j.completed_at else None,
            "error": j.error_message,
        }
        for j in recent_jobs
    ]

    return {
        "version": "1.3.0",
        "api_status": {
            "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
            "gemini_model": os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
            "tmdb_configured": bool(os.getenv("TMDB_API_KEY", "").strip()),
            "omdb_configured": bool(os.getenv("OMDB_API_KEY", "").strip()),
            "edge_tts_available": EDGE_TTS_AVAILABLE,
        },
        "usage_today": {
            "date": today.isoformat(),
            "gemini_calls": gemini_today,
            "gemini_limit": int(os.getenv("MAX_GEMINI_CALLS_PER_DAY", "20")),
            "gemini_remaining": max(
                0,
                int(os.getenv("MAX_GEMINI_CALLS_PER_DAY", "20")) - gemini_today,
            ),
        },
        "storage": {
            "total_bytes": total_bytes,
            "project_folders": project_folders,
        },
        "projects": {
            "total": total_projects,
        },
        "recent_jobs": recent,
    }


# ---------- YouTube metadata for the uploader ----------

UPLOADER_URL = "https://samuelprince123.github.io/chess/"


@app.get("/api/projects/{project_id}/youtube-metadata")
def youtube_metadata(project_id: int, db: Session = Depends(get_db)):
    """Suggest YouTube title + description based on project data."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    storyline_job = _latest_completed_job(db, project_id, "storyline")
    research_job = _latest_completed_job(db, project_id, "research")
    script_job = _latest_completed_job(db, project_id, "script")

    storyline = json.loads(storyline_job.result_json) if storyline_job and storyline_job.result_json else None
    research = json.loads(research_job.result_json) if research_job and research_job.result_json else None
    script = json.loads(script_job.result_json) if script_job and script_job.result_json else None

    # --- Build title ---
    title = project.movie_title
    if script and script.get("estimated_total_duration_seconds"):
        mins = round(script["estimated_total_duration_seconds"] / 60)
        title = f"{project.movie_title} — Full Movie Recap in {mins} Minutes"
    else:
        title = f"{project.movie_title} — Full Movie Recap"
    if len(title) > 100:
        title = title[:100]

    # --- Build description ---
    lines = []
    if storyline and storyline.get("logline"):
        lines.append(storyline["logline"])
        lines.append("")

    if research:
        tmdb = research.get("tmdb") or {}
        if tmdb.get("title"):
            meta_line = f"🎬 {tmdb['title']}"
            if tmdb.get("release_date"):
                meta_line += f" ({tmdb['release_date'][:4]})"
            if tmdb.get("genres"):
                meta_line += f" · {', '.join(tmdb['genres'])}"
            lines.append(meta_line)
        if tmdb.get("director"):
            lines.append(f"Director: {', '.join(tmdb['director'])}")
        if tmdb.get("cast"):
            cast_names = [c["name"] for c in tmdb["cast"][:5]]
            lines.append(f"Starring: {', '.join(cast_names)}")
        if tmdb.get("rating"):
            lines.append(f"Rating: {tmdb['rating']}/10")
        lines.append("")

    lines.append("This is an original movie recap narration. All commentary is written in our own words.")
    lines.append("")
    lines.append("#MovieRecap #MovieExplanation #FullMovie")
    description = "\n".join(lines)

    return {
        "project_id": project_id,
        "movie_title": project.movie_title,
        "suggested_title": title,
        "suggested_description": description,
        "uploader_url": UPLOADER_URL,
    }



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
    }


# ---------- One-click manifest publish (refresh + git push) ----------

@app.post("/api/manifest/publish")
def manifest_publish(db: Session = Depends(get_db)):
    """Refresh manifest + git add/commit/push in one call.

    This is what the 'Publish to cloud' button on the Video page calls.
    It makes mobile see the new video without needing the terminal.
    """
    try:
        manifest = _rebuild_manifest(db)
    except Exception as e:
        raise HTTPException(500, f"Manifest rebuild failed: {e}")

    project_root = Path(__file__).resolve().parent.parent.parent

    def _run(cmd, timeout=60):
        return subprocess.run(
            cmd,
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    # 1. Stage the manifest
    r = _run(["git", "add", "frontend/manifest.json"])
    if r.returncode != 0:
        raise HTTPException(500, f"git add failed: {r.stderr.strip() or r.stdout.strip()}")

    # 2. Check if there are staged changes
    diff = _run(["git", "diff", "--cached", "--quiet", "frontend/manifest.json"])
    has_changes = diff.returncode != 0
    committed = False

    if has_changes:
        r = _run(["git", "commit", "-m", "Update manifest"])
        if r.returncode != 0:
            raise HTTPException(
                500,
                f"git commit failed: {r.stderr.strip() or r.stdout.strip()}",
            )
        committed = True

    # 3. Push (even if no new commit — might have unpushed changes from earlier)
    r = _run(["git", "push"], timeout=120)
    if r.returncode != 0:
        raise HTTPException(
            500,
            f"git push failed: {r.stderr.strip() or r.stdout.strip()}",
        )

    return {
        "status": "published",
        "manifest_count": manifest["count"],
        "generated_at": manifest["generated_at"],
        "committed": committed,
        "message": (
            "Manifest updated + pushed to GitHub. Mobile will see it in 1-2 minutes."
            if committed
            else "Manifest already up to date. No new commit needed (push ran anyway)."
        ),
    }


# ---------- Storage summary + cleanup ----------

FREE_STORAGE_LIMIT_BYTES = 10 * 1024 * 1024 * 1024  # 10 GB B2 free tier


@app.get("/api/storage/summary")
def storage_summary():
    """Return total B2 usage, free limit, and per-file breakdown (newest first)."""
    from backend.app.cloud_storage import list_objects

    try:
        objects = list_objects()
    except Exception as e:
        raise HTTPException(500, f"Could not list bucket: {e}")

    total_bytes = sum(o["size"] for o in objects)
    free_limit = FREE_STORAGE_LIMIT_BYTES

    # Sort newest first for display
    objects_sorted = sorted(objects, key=lambda o: o["last_modified"], reverse=True)

    return {
        "used_bytes": total_bytes,
        "free_limit_bytes": free_limit,
        "remaining_bytes": max(0, free_limit - total_bytes),
        "percent_used": round((total_bytes / free_limit) * 100, 2) if free_limit else 0,
        "file_count": len(objects),
        "files": objects_sorted,
    }


@app.post("/api/storage/cleanup")
def storage_cleanup(payload: dict, db: Session = Depends(get_db)):
    """Delete the oldest N video files to free space.

    Request body:
        {"target_bytes": 5000000000}   -> delete oldest until total is under 5 GB
    OR:
        {"delete_count": 3}            -> delete the 3 oldest videos
    OR:
        {"keep_newest": 5}             -> keep only the 5 newest videos

    Only deletes videos/project_*/final.mp4 files. Does NOT touch other files.
    After deletion, rebuilds + publishes the manifest.
    """
    from backend.app.cloud_storage import delete_file, list_objects

    try:
        objects = list_objects()
    except Exception as e:
        raise HTTPException(500, f"Could not list bucket: {e}")

    # Only consider video files (skip test/hello.txt etc.)
    videos = [o for o in objects if o["key"].startswith("videos/") and o["key"].endswith("/final.mp4")]
    # Oldest first for deletion
    videos_sorted = sorted(videos, key=lambda o: o["last_modified"])

    target = None
    if "target_bytes" in payload:
        target_bytes = int(payload["target_bytes"])
        current = sum(o["size"] for o in objects)
        to_delete = []
        for v in videos_sorted:
            if current <= target_bytes:
                break
            to_delete.append(v)
            current -= v["size"]
        target = f"under {target_bytes} bytes"
    elif "delete_count" in payload:
        n = int(payload["delete_count"])
        to_delete = videos_sorted[:n]
        target = f"delete {n} oldest"
    elif "keep_newest" in payload:
        n = int(payload["keep_newest"])
        to_delete = videos_sorted[:-n] if len(videos_sorted) > n else []
        target = f"keep newest {n}"
    else:
        raise HTTPException(
            400,
            "Provide one of: target_bytes, delete_count, keep_newest",
        )

    deleted = []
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
    db.commit()

    # Rebuild manifest (won't include deleted projects anymore)
    try:
        manifest = _rebuild_manifest(db)
    except Exception as e:
        manifest = {"count": -1, "error": str(e)}

    return {
        "status": "deleted",
        "target": target,
        "deleted_count": len(deleted),
        "deleted_keys": deleted,
        "failed": failed,
        "manifest_count_after": manifest.get("count"),
    }


# ---------- Per-section TTS endpoints (B1-exact mode) ----------

@app.get("/api/projects/{project_id}/tts/sections")
def get_tts_sections(project_id: int, db: Session = Depends(get_db)):
    """Return list of section metadata from the latest TTS job (section mode only)."""
    job = (
        db.query(Job)
        .filter(Job.project_id == project_id, Job.step_name == "tts")
        .order_by(Job.id.desc())
        .first()
    )
    if not job or not job.result_json:
        raise HTTPException(404, "No TTS yet for this project")
    result = json.loads(job.result_json)
    if result.get("mode") != "sections":
        raise HTTPException(
            404,
            "TTS was generated in single-file mode — no sections available. "
            "Regenerate the script in clip-synced mode (with timing) first.",
        )
    return {
        "project_id": project_id,
        "mode": "sections",
        "sections": result.get("sections", []),
    }


@app.get("/api/projects/{project_id}/tts/section/{order}")
def get_tts_section_audio(project_id: int, order: int, db: Session = Depends(get_db)):
    """Serve an individual section MP3 (B1-exact mode)."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")
    path = (
        Path(__file__).resolve().parent.parent
        / "uploads" / f"project_{project_id}" / "sections" / f"section_{order}.mp3"
    )
    if not path.exists():
        raise HTTPException(404, f"Section {order} audio not found")
    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename=f"section-{order}-project-{project_id}.mp3",
    )


# ---------- Runtime settings (persisted to backend/settings.json) ----------

@app.get("/api/settings/script_wpm")
def get_script_wpm():
    """Get the current wpm setting (persisted, shared across devices)."""
    from backend.app.settings_store import get_setting
    return {"wpm": float(get_setting("script_wpm", 2.8))}


@app.put("/api/settings/script_wpm")
def set_script_wpm(payload: dict):
    """Set the wpm setting (persisted, shared across devices)."""
    from backend.app.settings_store import set_setting
    if "wpm" not in payload:
        raise HTTPException(400, "wpm is required")
    try:
        wpm = float(payload["wpm"])
    except (TypeError, ValueError):
        raise HTTPException(400, "wpm must be a number")
    wpm = max(1.5, min(5.0, wpm))
    set_setting("script_wpm", wpm)
    return {"wpm": wpm, "message": "saved"}


@app.get("/api/settings/batch_default_year")
def get_batch_default_year():
    """Get the persisted default year for batch import."""
    from backend.app.settings_store import get_setting
    return {"year": str(get_setting("batch_default_year", "") or "")}


@app.put("/api/settings/batch_default_year")
def set_batch_default_year(payload: dict):
    """Set the persisted default year. Empty string = cleared."""
    from backend.app.settings_store import set_setting
    year = str(payload.get("year", "") or "").strip()
    if year:
        if not year.isdigit() or len(year) != 4 or not (1900 <= int(year) <= 2100):
            raise HTTPException(400, "Year must be a 4-digit year (1900-2100) or empty")
    set_setting("batch_default_year", year)
    return {"year": year, "message": "saved"}


@app.get("/api/settings/script_target_words")
def get_script_target_words():
    from backend.app.settings_store import get_setting
    return {"target_words": float(get_setting("script_target_words", 550))}


@app.put("/api/settings/script_target_words")
def set_script_target_words(payload: dict):
    from backend.app.settings_store import set_setting
    if "target_words" not in payload:
        raise HTTPException(400, "target_words is required")
    try:
        tw = float(payload["target_words"])
    except (TypeError, ValueError):
        raise HTTPException(400, "target_words must be a number")
    tw = max(100, min(2000, tw))
    set_setting("script_target_words", tw)
    return {"target_words": tw, "message": "saved"}


@app.get("/api/settings/script_working_target")
def get_script_working_target():
    from backend.app.settings_store import get_setting
    return {"working_target": float(get_setting("script_working_target", 0))}


@app.put("/api/settings/script_working_target")
def set_script_working_target(payload: dict):
    from backend.app.settings_store import set_setting
    if "working_target" not in payload:
        raise HTTPException(400, "working_target is required")
    try:
        wt = float(payload["working_target"])
    except (TypeError, ValueError):
        raise HTTPException(400, "working_target must be a number")
    wt = max(100, min(2000, wt))
    set_setting("script_working_target", wt)
    return {"working_target": wt, "message": "saved"}


# ---------- Worker subprocess management ----------

WORKER_PID_FILE = Path(__file__).resolve().parent.parent / "worker.pid"
WORKER_LOG_FILE = Path(__file__).resolve().parent.parent / "worker.log"
WORKER_SCRIPT = Path(__file__).resolve().parent.parent.parent / "local-processor" / "worker.py"


def _is_pid_alive(pid: int) -> bool:
    """Check if a PID is alive on Windows via tasklist."""
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True, text=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return str(pid) in result.stdout
    except Exception:
        return False


def _get_worker_pid():
    """Return PID if worker is running, else None."""
    if not WORKER_PID_FILE.exists():
        return None
    try:
        pid = int(WORKER_PID_FILE.read_text().strip())
        if _is_pid_alive(pid):
            return pid
        return None
    except Exception:
        return None


@app.post("/api/worker/ensure")
def worker_ensure():
    """Ensure the worker subprocess is running. Spawns if not."""
    pid = _get_worker_pid()
    if pid:
        return {"running": True, "pid": pid, "message": "Worker already running"}

    if not WORKER_SCRIPT.exists():
        raise HTTPException(500, f"Worker script not found: {WORKER_SCRIPT}")

    try:
        with open(WORKER_LOG_FILE, "a", encoding="utf-8") as log:
            log.write(f"\n\n=== Worker started at {datetime.utcnow().isoformat()} ===\n")
            log.flush()
            # Force UTF-8 for the child's stdout/stderr — otherwise Windows uses cp1252
            # and Unicode characters (↓, ❌, ✓) crash the print() calls
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"
            env["PYTHONUNBUFFERED"] = "1"
            proc = subprocess.Popen(
                [sys.executable, str(WORKER_SCRIPT)],
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=str(WORKER_SCRIPT.parent.parent),
                env=env,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            )
        WORKER_PID_FILE.write_text(str(proc.pid), encoding="utf-8")
        return {"running": True, "pid": proc.pid, "message": "Worker started"}
    except Exception as e:
        raise HTTPException(500, f"Failed to spawn worker: {e}")


@app.get("/api/worker/status")
def worker_status():
    pid = _get_worker_pid()
    return {"running": bool(pid), "pid": pid}


@app.post("/api/worker/stop")
def worker_stop():
    """Stop the worker subprocess if running."""
    pid = _get_worker_pid()
    if not pid:
        return {"running": False, "message": "Worker not running"}
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], timeout=10, capture_output=True)
        try:
            WORKER_PID_FILE.unlink()
        except Exception:
            pass
        return {"running": False, "message": f"Worker {pid} stopped"}
    except Exception as e:
        raise HTTPException(500, f"Failed to stop worker: {e}")

# ---------- Pipeline automation endpoints ----------

@app.post("/api/pipeline/start")
def pipeline_start(payload: dict, db: Session = Depends(get_db)):
    """Enable pipeline for a list of project IDs."""
    ids = payload.get("project_ids") or []
    if not ids:
        raise HTTPException(400, "project_ids is required and must be a non-empty list")
    updated = []
    for pid in ids:
        p = db.get(Project, pid)
        if p and p.status in ("uploaded", "analyzed", "researched", "compared",
                              "storyline_ready", "script_ready", "tts_ready",
                              "video_ready"):
            p.pipeline_enabled = True
            p.pipeline_error = None
            updated.append(pid)
    db.commit()
    return {"enabled": updated, "count": len(updated)}


@app.post("/api/pipeline/continue/{project_id}")
def pipeline_continue(project_id: int, db: Session = Depends(get_db)):
    """Resume a failed project - restores status to just before failed stage."""
    from backend.app.pipeline import STAGE_TO_PREV_STATUS
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    failed_stage = p.pipeline_failed_stage
    if not failed_stage:
        raise HTTPException(400, "No failed stage to continue")
    prev = STAGE_TO_PREV_STATUS.get(failed_stage)
    if prev:
        p.status = prev
    p.pipeline_enabled = True
    p.pipeline_stage = None
    p.pipeline_failed_stage = None
    p.pipeline_error = None
    db.commit()
    return {"status": "resumed", "project_id": project_id, "next_stage": failed_stage}


@app.post("/api/pipeline/cancel/{project_id}")
def pipeline_cancel(project_id: int, db: Session = Depends(get_db)):
    """Disable pipeline for a project."""
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    p.pipeline_enabled = False
    db.commit()
    return {"status": "cancelled", "project_id": project_id}


@app.get("/api/pipeline/status")
def pipeline_status(db: Session = Depends(get_db)):
    """Return all pipeline projects with stage, state, error + music + script details."""
    from backend.app.pipeline import get_next_stage

    def _latest_completed(pid, step):
        return (
            db.query(Job)
            .filter(Job.project_id == pid, Job.step_name == step, Job.status == "completed")
            .order_by(Job.id.desc())
            .first()
        )

    projects = db.query(Project).filter(
        or_(Project.pipeline_enabled == True,
            Project.pipeline_failed_stage.isnot(None))
    ).order_by(Project.id.asc()).all()

    result = []
    for p in projects:
        next_stage = get_next_stage(p)
        if p.pipeline_stage:
            state = "running"
            display_stage = p.pipeline_stage
        elif p.pipeline_failed_stage:
            state = "failed"
            display_stage = p.pipeline_failed_stage
        elif p.status == "published":
            state = "done"
            display_stage = "published"
        elif p.pipeline_enabled:
            if p.status in ("queued_for_export", "video_processing"):
                state = "waiting_worker"
                display_stage = "video_export"
            elif next_stage:
                state = "queued"
                display_stage = next_stage
            else:
                state = "done"
                display_stage = p.status
        else:
            state = "disabled"
            display_stage = p.status

        # ---- Music candidates (from video_export job) ----
        music = []
        try:
            ve_job = _latest_completed(p.id, "video_export")
            if ve_job and ve_job.result_json:
                ve_data = json.loads(ve_job.result_json)
                for mc in (ve_data.get("music_candidates") or []):
                    music.append({
                        "title": mc.get("title", ""),
                        "artist": mc.get("artist", ""),
                        "license": mc.get("license", ""),
                        "duration": mc.get("duration"),
                    })
        except Exception as e:
            print(f"[pipeline/status] music parse error for #{p.id}: {e}", flush=True)

        # ---- Script word count (from script job) ----
        script_info = None
        try:
            sc_job = _latest_completed(p.id, "script")
            if sc_job and sc_job.result_json:
                sc_data = json.loads(sc_job.result_json)
                script_info = {
                    "total_words": sc_data.get("total_words"),
                    "target_words": sc_data.get("target_words"),
                    "working_target": sc_data.get("working_target_final"),
                    "matched": sc_data.get("word_count_matched"),
                }
        except Exception as e:
            print(f"[pipeline/status] script parse error for #{p.id}: {e}", flush=True)

        result.append({
            "project_id": p.id,
            "movie_title": p.movie_title,
            "status": p.status,
            "current_stage": p.pipeline_stage,
            "next_stage": next_stage,
            "display_stage": display_stage,
            "state": state,
            "error": p.pipeline_error,
            "failed_stage": p.pipeline_failed_stage,
            "pipeline_enabled": p.pipeline_enabled,
            "music": music,
            "script": script_info,
        })

    summary = {
        "running": sum(1 for x in result if x["state"] == "running"),
        "queued": sum(1 for x in result if x["state"] == "queued"),
        "waiting_worker": sum(1 for x in result if x["state"] == "waiting_worker"),
        "failed": sum(1 for x in result if x["state"] == "failed"),
        "done": sum(1 for x in result if x["state"] == "done"),
        "total": len(result),
    }
    return {"summary": summary, "projects": result}

