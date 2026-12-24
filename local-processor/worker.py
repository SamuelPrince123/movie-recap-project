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


def download_sections(project_id, sections_meta, sections_dir):
    """Download all section MP3s from the backend."""
    sections_dir.mkdir(parents=True, exist_ok=True)
    for sec in sections_meta:
        url = f"{API_BASE}/api/projects/{project_id}/tts/section/{sec['order']}"
        target = sections_dir / sec["filename"]
        download(url, target)


def combine_single_from_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path, clip_dur: float):
    """Fallback: concatenate all sections into one audio, play from t=0.

    Used when section timings are too imbalanced for B1-exact.
    Result: natural-speed narration, no silence, slight drift (like B1-simple).
    """
    # Concatenate all section MP3s into one audio file
    concat_input_args = []
    concat_inputs = []
    for i, sec in enumerate(sections_meta):
        sec_path = sections_dir / sec["filename"]
        if not sec_path.exists():
            raise RuntimeError(f"Section {sec['order']} missing at {sec_path}")
        concat_input_args += ["-i", str(sec_path)]
        concat_inputs.append(f"[{i}:a]")

    narr_concat = output.parent / "_narration_concat.mp3"
    filter_str = f"{''.join(concat_inputs)}concat=n={len(sections_meta)}:v=0:a=1[out]"
    concat_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    concat_cmd += concat_input_args
    concat_cmd += ["-filter_complex", filter_str, "-map", "[out]", str(narr_concat)]
    r = subprocess.run(concat_cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Section concat failed: {r.stderr[-500:]}")

    narr_dur = ffprobe_duration(narr_concat)
    print(f"    Fallback: concatenated narration = {narr_dur:.1f}s (clip = {clip_dur:.1f}s)")

    # Now combine like single-file mode
    clip_dur2, narr_dur2, looped = combine(clip, narr_concat, output)
    try:
        narr_concat.unlink(missing_ok=True)
    except Exception:
        pass
    return clip_dur2, narr_dur2, looped


def combine_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path):
    """Exact-timing v5 — atempo 0.85-1.4 (perfect narration) + tiered gap fill.

    Per-section behavior:
      - Long (ratio > 1.4): atempo 1.4 + trim + fade (fast — that's what user liked)
      - In range (0.85-1.4): atempo = ratio -> exact fit, no cut/pad
      - Short (ratio < 0.85): atempo 0.85 -> slower narration, then fill the
        REMAINING gap using tiers:
          * gap < 3s    -> silence pad
          * gap 3-7s    -> original clip audio (full volume)
          * gap > 7s    -> 7s original clip audio, rest at 25% ambient

    Sync is exact — narration starts at target_start_seconds.
    No more pure-silence gaps > 3s.
    """
    clip_dur = ffprobe_duration(clip)
    n = len(sections_meta)
    if n == 0:
        raise RuntimeError("No sections provided to combine_sections")
    sections_meta = sorted(sections_meta, key=lambda x: int(x["order"]))

    sum_targets = sum(float(s["target_duration_seconds"]) for s in sections_meta)
    print(f"    EXACT mode: {n} sections, sum_targets={sum_targets:.1f}s, clip={clip_dur:.1f}s")

    if sum_targets > 0 and abs(sum_targets - clip_dur) > 5:
        scale = clip_dur / sum_targets
        print(f"    WARN: scaling targets by {scale:.3f}")
        sections_meta = [
            {
                **sec,
                "target_duration_seconds": float(sec["target_duration_seconds"]) * scale,
                "target_start_seconds": float(sec.get("target_start_seconds", 0)) * scale,
            }
            for sec in sections_meta
        ]

    # Check if clip has audio track (needed for tier 2/3 gap fill)
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(clip)],
            capture_output=True, text=True, timeout=10
        )
        clip_has_audio = bool(r.stdout.strip())
    except Exception:
        clip_has_audio = False
    if not clip_has_audio:
        print(f"    WARN: clip has no audio track — gaps will be silent")

    input_args = []
    filters = []
    concat_inputs = []

    long_trimmed = 0
    in_range = 0
    gap_silence = 0
    gap_orig = 0
    gap_ambient = 0

    ATEMPO_MIN = 0.9   # 10% slowdown max
    ATEMPO_MAX = 1.1   # 10% speedup max (user: "5-10% per scene, no more")
    GAP_TIER_SILENCE_MAX = 3.0
    GAP_TIER_AMBIENT_MAX = 7.0
    AMBIENT_VOLUME = 0.25
    AFMT = "aformat=sample_fmts=fltp:channel_layouts=stereo:sample_rates=48000"

    for i, sec in enumerate(sections_meta):
        sec_path = sections_dir / sec["filename"]
        if not sec_path.exists():
            raise RuntimeError(f"Section {sec['order']} missing: {sec_path}")

        input_args += ["-i", str(sec_path)]

        actual = float(sec["actual_duration_seconds"])
        target = float(sec["target_duration_seconds"])
        start = float(sec["target_start_seconds"])
        if target <= 0:
            target = actual
        ratio = actual / target if target > 0 else 1.0

        if ratio > ATEMPO_MAX:
            # LONG — atempo 1.4 (fast) + trim + fade cut
            atempo = ATEMPO_MAX
            fade_start = max(0.0, target - 0.8)
            filters.append(
                f"[{i}:a]{AFMT},atempo={atempo:.4f},atrim=0:{target:.3f},"
                f"afade=t=out:st={fade_start:.3f}:d=0.8[s{i}]"
            )
            long_trimmed += 1
            print(f"    [{sec['order']}] LONG ratio={ratio:.2f} -> atempo 1.4 + fade cut")

        elif ratio >= ATEMPO_MIN:
            # IN RANGE — exact fit (no cut, no gap)
            atempo = ratio
            filters.append(
                f"[{i}:a]{AFMT},atempo={atempo:.4f},apad,atrim=0:{target:.3f}[s{i}]"
            )
            in_range += 1

        else:
            # SHORT — atempo 1.0 (natural), tiered gap fill (silence / orig / ambient)
            atempo = 1.0
            stretched = actual / atempo
            gap_dur = max(0.0, target - stretched)

            if not clip_has_audio or gap_dur < GAP_TIER_SILENCE_MAX:
                # Gap too small (<3s) or clip is silent -> silence pad
                filters.append(
                    f"[{i}:a]{AFMT},atempo={atempo:.4f},apad,atrim=0:{target:.3f}[s{i}]"
                )
                gap_silence += 1

            elif gap_dur <= GAP_TIER_AMBIENT_MAX:
                # 3-7s gap -> original clip audio
                gap_start = min(start + stretched, clip_dur)
                gap_end = min(start + target, clip_dur)
                filters.append(
                    f"[{i}:a]{AFMT},atempo={atempo:.4f},atrim=0:{stretched:.3f}[n{i}]"
                )
                filters.append(
                    f"[{n}:a]{AFMT},atrim={gap_start:.3f}:{gap_end:.3f},"
                    f"asetpts=PTS-STARTPTS[g{i}]"
                )
                filters.append(f"[n{i}][g{i}]concat=n=2:v=0:a=1[s{i}]")
                gap_orig += 1
                print(f"    [{sec['order']}] SHORT ratio={ratio:.2f} -> atempo {atempo:.2f} + {gap_dur:.1f}s orig audio")

            else:
                # >7s gap -> 7s original audio + rest 25% ambient
                gap_start = min(start + stretched, clip_dur)
                gap_end = min(start + target, clip_dur)
                filters.append(
                    f"[{i}:a]{AFMT},atempo={atempo:.4f},atrim=0:{stretched:.3f}[n{i}]"
                )
                filters.append(
                    f"[{n}:a]{AFMT},atrim={gap_start:.3f}:{gap_start+7:.3f},"
                    f"asetpts=PTS-STARTPTS[gf{i}]"
                )
                filters.append(
                    f"[{n}:a]{AFMT},atrim={gap_start+7:.3f}:{gap_end:.3f},"
                    f"asetpts=PTS-STARTPTS,volume={AMBIENT_VOLUME}[ga{i}]"
                )
                filters.append(f"[n{i}][gf{i}][ga{i}]concat=n=3:v=0:a=1[s{i}]")
                gap_ambient += 1
                print(f"    [{sec['order']}] SHORT ratio={ratio:.2f} -> atempo {atempo:.2f} + 7s orig + {gap_dur-7:.1f}s ambient")

        concat_inputs.append(f"[s{i}]")

    if n > 1:
        filters.append(f"{''.join(concat_inputs)}concat=n={n}:v=0:a=1[outa]")
    else:
        filters.append(f"{concat_inputs[0]}anull[outa]")

    input_args += ["-i", str(clip)]
    clip_idx = n

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    cmd += input_args
    cmd += ["-filter_complex", ";".join(filters)]
    cmd += ["-map", f"{clip_idx}:v:0"]
    cmd += ["-map", "[outa]"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "23"]
    cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += ["-t", f"{clip_dur:.3f}"]
    cmd += [str(output)]

    print(f"    Summary: long={long_trimmed} in-range={in_range} gap-silence={gap_silence} gap-orig={gap_orig} gap-ambient={gap_ambient}")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{result.stderr[-1500:]}")

    return clip_dur, clip_dur, False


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

        # Detect TTS mode (sections = B1-exact, single = legacy)
        try:
            tts_info = requests.get(
                f"{API_BASE}/api/projects/{project_id}/tts", timeout=30
            ).json()
            tts = tts_info.get("tts") or {}
            mode = tts.get("mode", "single")
        except Exception as e:
            print(f"  (could not fetch TTS info: {e} — falling back to single mode)")
            mode = "single"
            tts = {}

        if mode == "sections":
            sections_meta = tts.get("sections") or []
            if not sections_meta:
                raise RuntimeError("TTS is in sections mode but returned no sections data")
            print(f"  ↓ EXACT mode: {len(sections_meta)} sections to download...")
            sections_dir = job_dir / "sections"
            download_sections(project_id, sections_meta, sections_dir)
            print(f"    {len(sections_meta)} section MP3s downloaded")

            clip_dur, narr_dur, looped = combine_sections(
                clip_path, sections_meta, sections_dir, output_path
            )
            print(f"  ✓ Combined (EXACT) → {output_path.stat().st_size / (1024 * 1024):.2f} MB")
        else:
            print(f"  ↓ Downloading narration (single-file mode)...")
            download(f"{API_BASE}/api/projects/{project_id}/download/narration", narr_path)
            print(f"    {narr_path.stat().st_size / (1024 * 1024):.2f} MB")

            clip_dur, narr_dur, looped = combine(clip_path, narr_path, output_path)
            print(f"  ✓ Combined (single-file) → {output_path.stat().st_size / (1024 * 1024):.2f} MB")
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
