"""Movie Recap Studio — Local Video Processing Worker

Polls the backend for pending video_export jobs, downloads the clip and
narration, combines them with FFmpeg, and uploads the final video.

Run with:  python local-processor/worker.py
Stop with: Ctrl + C
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

API_BASE = os.getenv("WORKER_API_BASE", "http://127.0.0.1:8000")
POLL_INTERVAL = 5  # seconds between polls
WORK_ROOT = Path(__file__).resolve().parent / "work"
WORK_ROOT.mkdir(exist_ok=True)


# ---------- Helpers ----------

def ffprobe_duration(path: Path) -> float:
    """Return duration of a media file in seconds using ffprobe."""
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


def download(url: str, target: Path) -> None:
    """Stream-download a URL to a file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(target, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)


def combine(clip: Path, narration: Path, output: Path):
    """Combine clip + narration into final MP4.

    Strategy:
      - Narration <= clip: direct combine (no loop, no change).
      - Narration > clip by <= 20%: atempo speedup to fit exactly (no loop).
      - Narration > clip by > 20%: loop the clip (last resort).

    Returns: (clip_dur, narr_dur, looped)
    """
    clip_dur = ffprobe_duration(clip)
    narr_dur = ffprobe_duration(narration)

    overrun_pct = ((narr_dur - clip_dur) / clip_dur) * 100 if clip_dur > 0 else 0
    atempo = 1.0
    strategy = "direct"
    looped = False

    if narr_dur <= clip_dur + 0.05:
        strategy = "direct"
        output_dur = narr_dur
    elif overrun_pct <= 20:
        strategy = "atempo"
        atempo = narr_dur / clip_dur
        output_dur = clip_dur
    else:
        strategy = "loop"
        output_dur = narr_dur
        looped = True

    output.parent.mkdir(parents=True, exist_ok=True)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    if looped:
        cmd += ["-stream_loop", "-1"]
    cmd += ["-i", str(clip)]
    cmd += ["-i", str(narration)]

    if strategy == "atempo":
        cmd += ["-filter_complex", f"[1:a]atempo={atempo:.4f}[a]"]
        audio_map = "[a]"
    else:
        audio_map = "1:a:0"

    cmd += [
        "-t", f"{output_dur:.3f}",
        "-map", "0:v:0",
        "-map", audio_map,
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        str(output),
    ]

    print(f"    FFmpeg: clip={clip_dur:.1f}s  narration={narr_dur:.1f}s  "
          f"strategy={strategy}  atempo={atempo:.3f}  looping={looped}")
    if strategy == "atempo" and atempo > 1.15:
        print(f"    WARN: atempo {atempo:.3f}x is noticeable (voice ~{int((atempo-1)*100)}% faster)")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed: {result.stderr[-1000:]}")

    return clip_dur, narr_dur, looped


# ---------- Job processing ----------

def process_job(job: dict) -> None:
    job_id = job["job_id"]
    project_id = job["project_id"]
    movie_title = job.get("movie_title", "")

    print(f"\n=== Job {job_id} — Project #{project_id}: {movie_title} ===")

    job_dir = WORK_ROOT / f"job_{job_id}"
    job_dir.mkdir(exist_ok=True)
    clip_path = job_dir / "clip.mp4"
    narr_path = job_dir / "narration.mp3"
    output_path = job_dir / "final.mp4"

    try:
        print(f"  ↓ Downloading clip...")
        download(f"{API_BASE}/api/projects/{project_id}/download/clip", clip_path)
        print(f"    {clip_path.stat().st_size / (1024 * 1024):.2f} MB")

        print(f"  ↓ Downloading narration...")
        download(f"{API_BASE}/api/projects/{project_id}/download/narration", narr_path)
        print(f"    {narr_path.stat().st_size / (1024 * 1024):.2f} MB")

        clip_dur, narr_dur, looped = combine(clip_path, narr_path, output_path)
        print(f"  ✓ Combined → {output_path.stat().st_size / (1024 * 1024):.2f} MB")
        if looped:
            print(f"  ⚠️  Clip was looped ({clip_dur:.1f}s → {narr_dur:.1f}s)")

        print(f"  ↑ Uploading final video...")
        with open(output_path, "rb") as f:
            r = requests.post(
                f"{API_BASE}/api/projects/{project_id}/worker/complete",
                files={"file": ("final.mp4", f, "video/mp4")},
                data={
                    "clip_duration": clip_dur,
                    "narration_duration": narr_dur,
                },
                timeout=600,
            )
        r.raise_for_status()
        print(f"  ✅ Job {job_id} complete.")

    except Exception as e:
        print(f"  ❌ Job {job_id} failed: {e}")
        try:
            requests.post(
                f"{API_BASE}/api/projects/{project_id}/worker/fail",
                json={"error": str(e)},
                timeout=30,
            )
        except Exception:
            pass


def poll_once() -> bool:
    """Check for a job. Returns True if a job was processed."""
    try:
        r = requests.get(f"{API_BASE}/api/worker/next-job", timeout=30)
    except requests.RequestException as e:
        print(f"  (backend unreachable: {e})")
        return False

    if r.status_code == 204:
        return False  # no job waiting

    if r.status_code != 200:
        print(f"  (unexpected {r.status_code} from backend)")
        return False

    process_job(r.json())
    return True


def main():
    print("Movie Recap Studio — Local Worker")
    print(f"Backend:    {API_BASE}")
    print(f"Poll every: {POLL_INTERVAL}s")
    print(f"Work dir:   {WORK_ROOT}")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            did_work = poll_once()
            if not did_work:
                time.sleep(POLL_INTERVAL)
    except KeyboardInterrupt:
        print("\n\nWorker stopped by user.")
        sys.exit(0)


if __name__ == "__main__":
    main()
