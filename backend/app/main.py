import json
from datetime import datetime
from typing import List

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from backend.app.database import Job, Project, get_db, init_db
from backend.app.schemas import ProjectCreate, ProjectOut
from backend.app.uploads import list_project_files, save_upload

app = FastAPI(title="Movie Recap Studio API", version="0.3.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # TODO: restrict to FRONTEND_ORIGIN once deployed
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
    return {"status": "ok", "version": "0.3.0"}


# ---------- Projects ----------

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


# ---------- Uploads ----------

@app.post("/api/projects/{project_id}/upload")
async def upload_clip(
    project_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload the source movie clip for a project."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    try:
        saved_path, size = save_upload(project_id, file.filename or "upload.bin", file.file)
    except ValueError as e:
        raise HTTPException(400, str(e))

    # Record the upload step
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
