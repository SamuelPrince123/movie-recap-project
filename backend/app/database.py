from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

# Database file lives inside backend/ — one file, no server needed.
DB_PATH = Path(__file__).resolve().parent.parent / "movie_recap.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},  # FastAPI uses threads
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Project(Base):
    """One row per movie recap project."""

    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    movie_title = Column(String(255), nullable=False)
    status = Column(String(32), default="created", nullable=False)
    # status values: created, uploading, analyzing, researching,
    #                comparing, building_storyline, scripting,
    #                tts, video_processing, exporting, completed, failed
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    error_message = Column(Text, nullable=True)

    # Pipeline automation fields
    pipeline_enabled = Column(Boolean, default=False)          # user enabled pipeline
    pipeline_stage = Column(String(32), nullable=True)         # currently running stage
    pipeline_failed_stage = Column(String(32), nullable=True)  # last failed stage (for Continue)
    pipeline_error = Column(Text, nullable=True)               # last error message

    jobs = relationship("Job", back_populates="project", cascade="all, delete-orphan")


class Job(Base):
    """One row per processing step within a project."""

    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    step_name = Column(String(64), nullable=False)
    # step_name examples: upload, gemini_analysis, research,
    #                     comparison, storyline, script, tts, video_export
    status = Column(String(32), default="pending", nullable=False)
    # status: pending, processing, completed, failed
    result_json = Column(Text, nullable=True)   # JSON string with step output
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    project = relationship("Project", back_populates="jobs")


def init_db():
    """Create tables if they don't exist yet. Safe to call repeatedly."""
    Base.metadata.create_all(bind=engine)
    # Migration: ensure pipeline columns exist on older DBs
    import sqlite3
    try:
        _db = sqlite3.connect(str(DB_PATH))
        cols = [r[1] for r in _db.execute("PRAGMA table_info(projects)")]
        for col, coltype in [
            ("pipeline_enabled", "BOOLEAN DEFAULT 0"),
            ("pipeline_stage", "TEXT"),
            ("pipeline_failed_stage", "TEXT"),
            ("pipeline_error", "TEXT"),
        ]:
            if col not in cols:
                _db.execute(f"ALTER TABLE projects ADD COLUMN {col} {coltype}")
        _db.commit()
        _db.close()
    except Exception as e:
        print(f"[migration] warning: {e}", flush=True)


def get_db():
    """FastAPI dependency — gives a database session, closes it when done."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
