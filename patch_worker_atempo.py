from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

new_combine = '''def combine(clip: Path, narration: Path, output: Path):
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

    return clip_dur, narr_dur, looped'''

start_marker = "def combine(clip: Path, narration: Path, output: Path):"
end_marker = "return clip_dur, narr_dur, looped"

idx1 = s.find(start_marker)
if idx1 == -1:
    print("!! combine() start not found")
    raise SystemExit(1)
idx2 = s.find(end_marker, idx1)
if idx2 == -1:
    print("!! combine() end not found")
    raise SystemExit(1)
end_pos = idx2 + len(end_marker)

s = s[:idx1] + new_combine + s[end_pos:]
p.write_text(s, encoding="utf-8")
print("SUCCESS: worker.py combine() updated with atempo safety")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
