from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ProjectCreate(BaseModel):
    """What the client sends when creating a project."""
    movie_title: str


class ProjectOut(BaseModel):
    """What the API returns for a project."""
    id: int
    movie_title: str
    status: str
    created_at: datetime
    updated_at: datetime
    error_message: Optional[str] = None

    class Config:
        from_attributes = True  # SQLAlchemy object → Pydantic model


class TTSRequest(BaseModel):
    """Voice, speed, and pitch for Edge TTS generation."""
    voice: str = "en-US-GuyNeural"
    rate: str = "+0%"
    pitch: str = "+0Hz"
