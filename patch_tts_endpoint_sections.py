from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

# ---- 1. Add helpers right after _build_youtube_metadata ----
anchor_meta = '    return {"suggested_title": title, "suggested_description": "\\n".join(lines)}'

helpers = anchor_meta + '''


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
        raise RuntimeError(f"ffmpeg concat failed: {r.stderr[-500:]}")'''

if anchor_meta not in s:
    print("!! _build_youtube_metadata return anchor not found")
    raise SystemExit(1)
s = s.replace(anchor_meta, helpers, 1)
print("1/3 helpers added (_script_has_section_timing, _concat_sections_to_mp3)")

# ---- 2. Replace the entire tts_project function ----
start_marker = '@app.post("/api/projects/{project_id}/tts")'
end_marker = '\n\n@app.get("/api/projects/{project_id}/tts")'

idx1 = s.find(start_marker)
idx2 = s.find(end_marker)
if idx1 == -1 or idx2 == -1:
    print(f"!! tts_project boundaries not found: idx1={idx1}, idx2={idx2}")
    raise SystemExit(1)

new_tts_fn = '''@app.post("/api/projects/{project_id}/tts")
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
    }'''

s = s[:idx1] + new_tts_fn + s[idx2:]
print("2/3 tts_project function replaced with section-mode logic")

# ---- 3. Add new endpoints at end of file ----
new_endpoints = '''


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
    )'''

if "/tts/sections" not in s:
    s = s + new_endpoints
    print("3/3 per-section endpoints added")
else:
    print("3/3 per-section endpoints already exist - skipping")

# ---- Also: make sure generate_sections_audio is imported ----
if "generate_sections_audio" not in s.split("def ")[0]:
    old_import = "from backend.app.tts import generate_audio, get_voices_cached"
    new_import = "from backend.app.tts import generate_audio, generate_sections_audio, get_voices_cached"
    if old_import in s:
        s = s.replace(old_import, new_import, 1)
        print("   also imported generate_sections_audio")
    else:
        print("!! generate_audio import line not found")

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: main.py updated for B1-exact TTS section mode, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
