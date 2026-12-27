"""Automated pipeline runner.

Each project with pipeline_enabled=True gets a per-project asyncio task
that walks it through stages: analysis -> research -> comparison -> storyline
-> script -> tts -> video_export -> publish.

Per-stage asyncio.Lock ensures only ONE project is at any stage at a time
(the "pipeline" concurrency model).

Errors stop that project's task and record the failed stage; user clicks
Continue on the Pipeline page to resume.
"""
import asyncio
import httpx

from backend.app.database import Project, SessionLocal
from backend.app.settings_store import get_setting

API_BASE = "http://127.0.0.1:8000"

STAGES_ORDER = [
    "analysis", "research", "comparison", "storyline",
    "script", "tts", "video_export", "publish",
]

STATUS_TO_NEXT_STAGE = {
    "uploaded": "analysis",
    "analyzed": "research",
    "researched": "comparison",
    "compared": "storyline",
    "storyline_ready": "script",
    "script_ready": "tts",
    "tts_ready": "video_export",
    "queued_for_export": None,
    "video_processing": None,
    "video_ready": "publish",
    "published": None,
    "failed": None,
    "exported_deleted": None,
}

STAGE_TO_PREV_STATUS = {
    "analysis": "uploaded",
    "research": "analyzed",
    "comparison": "researched",
    "storyline": "compared",
    "script": "storyline_ready",
    "tts": "script_ready",
    "video_export": "tts_ready",
    "publish": "video_ready",
}

stage_locks = {stage: asyncio.Lock() for stage in STAGES_ORDER}
running_tasks = {}


def get_next_stage(project):
    if project.pipeline_failed_stage:
        return project.pipeline_failed_stage
    return STATUS_TO_NEXT_STAGE.get(project.status)


async def _call_api(method, path, json_payload=None, timeout=900):
    url = API_BASE + path
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.request(method, url, json=json_payload)
    except Exception as e:
        raise Exception(f"Connection error: {e}")
    if r.status_code >= 400:
        try:
            err = r.json()
            detail = err.get("detail", str(err))
        except Exception:
            detail = r.text[:200] or str(r.status_code)
        raise Exception(f"HTTP {r.status_code}: {detail}")
    return r.json()


async def _run_stage(project_id, stage):
    if stage == "analysis":
        await _call_api("POST", f"/api/projects/{project_id}/analyze")
    elif stage == "research":
        await _call_api("POST", f"/api/projects/{project_id}/research")
    elif stage == "comparison":
        await _call_api("POST", f"/api/projects/{project_id}/compare")
    elif stage == "storyline":
        await _call_api("POST", f"/api/projects/{project_id}/storyline")
    elif stage == "script":
        await _call_api("POST", f"/api/projects/{project_id}/script?mode=clip_synced")
    elif stage == "tts":
        voice = get_setting("tts_voice", "en-CA-LiamNeural") or "en-CA-LiamNeural"
        rate = get_setting("tts_rate", "+0%") or "+0%"
        pitch = get_setting("tts_pitch", "+0Hz") or "+0Hz"
        await _call_api("POST", f"/api/projects/{project_id}/tts",
                        json_payload={"voice": voice, "rate": rate, "pitch": pitch})
    elif stage == "video_export":
        await _call_api("POST", f"/api/projects/{project_id}/video")
    elif stage == "publish":
        await _call_api("POST", "/api/manifest/publish", timeout=1200)
    else:
        raise Exception(f"Unknown stage: {stage}")


def _mark_stage_running(project_id, stage) -> bool:
    with SessionLocal() as db:
        p = db.get(Project, project_id)
        if not p or p.pipeline_stage is not None:
            return False
        p.pipeline_stage = stage
        db.commit()
        return True


def _clear_stage(project_id, success, error=None, stage=None):
    with SessionLocal() as db:
        p = db.get(Project, project_id)
        if not p:
            return
        p.pipeline_stage = None
        if success:
            p.pipeline_failed_stage = None
            p.pipeline_error = None
            if stage == "publish":
                p.status = "published"
        else:
            p.pipeline_failed_stage = stage
            p.pipeline_error = error
            p.pipeline_enabled = False
            p.status = "failed"
        db.commit()


async def _run_project_pipeline(project_id):
    while True:
        with SessionLocal() as db:
            p = db.get(Project, project_id)
            if not p or not p.pipeline_enabled:
                return
            stage = get_next_stage(p)
            if not stage:
                return

        lock = stage_locks[stage]
        async with lock:
            with SessionLocal() as db:
                p = db.get(Project, project_id)
                if not p or not p.pipeline_enabled:
                    return
                stage = get_next_stage(p)
                if not stage:
                    return

            if not _mark_stage_running(project_id, stage):
                return

            print(f"[pipeline] project {project_id}: starting {stage}", flush=True)
            try:
                await _run_stage(project_id, stage)
                print(f"[pipeline] project {project_id}: {stage} OK", flush=True)
                _clear_stage(project_id, success=True, stage=stage)
            except Exception as e:
                print(f"[pipeline] project {project_id}: {stage} FAILED: {e}", flush=True)
                _clear_stage(project_id, success=False, error=str(e), stage=stage)
                return


async def pipeline_manager():
    print("[pipeline] manager started", flush=True)
    while True:
        await asyncio.sleep(5)
        try:
            with SessionLocal() as db:
                enabled = db.query(Project).filter(
                    Project.pipeline_enabled == True
                ).order_by(Project.id.asc()).all()
                to_spawn = []
                for p in enabled:
                    if p.id in running_tasks:
                        continue
                    if not get_next_stage(p):
                        continue
                    to_spawn.append(p.id)

            for pid in to_spawn:
                task = asyncio.create_task(_run_project_pipeline(pid))
                running_tasks[pid] = task
                task.add_done_callback(lambda t, p=pid: running_tasks.pop(p, None))
        except Exception as e:
            print(f"[pipeline] manager tick error: {e}", flush=True)
