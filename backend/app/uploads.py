"""File upload helpers for Movie Recap Studio."""
from pathlib import Path
from typing import BinaryIO, Tuple

UPLOAD_ROOT = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_ROOT.mkdir(exist_ok=True)

MAX_UPLOAD_BYTES = 500 * 1024 * 1024  # 500 MB
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def project_folder(project_id: int) -> Path:
    p = UPLOAD_ROOT / f"project_{project_id}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def save_upload(project_id: int, original_filename: str, stream: BinaryIO) -> Tuple[Path, int]:
    """Stream-save an uploaded file to disk. Returns (saved_path, size_bytes)."""
    ext = Path(original_filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )

    folder = project_folder(project_id)
    target = folder / f"original{ext}"

    size = 0
    with open(target, "wb") as f:
        while True:
            chunk = stream.read(1024 * 1024)  # 1 MB at a time
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                f.close()
                target.unlink(missing_ok=True)
                raise ValueError(
                    f"File too large. Maximum allowed is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
                )
            f.write(chunk)

    return target, size


def list_project_files(project_id: int):
    """Return info about files currently stored for a project."""
    folder = project_folder(project_id)
    files = []
    for path in sorted(folder.iterdir()):
        if path.is_file():
            files.append({
                "name": path.name,
                "size_bytes": path.stat().st_size,
                "modified": path.stat().st_mtime,
            })
    return files
