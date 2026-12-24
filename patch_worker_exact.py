from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

# ---- 1. Insert combine_sections + download_sections after combine() ----
marker = "    return clip_dur, narr_dur, looped\n"

idx = s.find(marker)
if idx == -1:
    print("!! combine() return not found")
    raise SystemExit(1)

new_funcs = '''    return clip_dur, narr_dur, looped


def download_sections(project_id, sections_meta, sections_dir):
    """Download all section MP3s from the backend."""
    sections_dir.mkdir(parents=True, exist_ok=True)
    for sec in sections_meta:
        url = f"{API_BASE}/api/projects/{project_id}/tts/section/{sec['order']}"
        target = sections_dir / sec["filename"]
        download(url, target)


def combine_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path):
    """Exact-timing combine: place each section at its target position.

    Each section's audio is padded/trimmed to its target_duration_seconds,
    then all sections are concatenated in order. Total = clip duration.
    """
    clip_dur = ffprobe_duration(clip)
    n = len(sections_meta)

    if n == 0:
        raise RuntimeError("No sections provided to combine_sections")

    # Sort by order (defensive)
    sections_meta = sorted(sections_meta, key=lambda x: int(x["order"]))

    sum_targets = sum(float(s["target_duration_seconds"]) for s in sections_meta)
    print(f"    EXACT mode: {n} sections, sum_targets={sum_targets:.1f}s, clip={clip_dur:.1f}s")
    if abs(sum_targets - clip_dur) > 2:
        print(f"    WARN: sum_targets ({sum_targets:.1f}s) differs from clip ({clip_dur:.1f}s) by {abs(sum_targets - clip_dur):.1f}s")

    input_args = []
    filters = []
    concat_inputs = []

    for i, sec in enumerate(sections_meta):
        sec_path = sections_dir / sec["filename"]
        if not sec_path.exists():
            raise RuntimeError(f"Section {sec['order']} missing at {sec_path}")

        input_args += ["-i", str(sec_path)]

        actual = float(sec["actual_duration_seconds"])
        target = float(sec["target_duration_seconds"])

        if target <= 0:
            print(f"    WARN: section {sec['order']} target_duration_seconds={target}, using actual as fallback")
            target = actual

        if actual > target * 1.03:
            atempo = actual / target
            if atempo > 1.2:
                atempo = 1.2
                print(f"    WARN: section {sec['order']} atempo capped at 1.2 (actual/target={actual/target:.2f})")
            filters.append(f"[{i}:a]atempo={atempo:.4f},apad,atrim=0:{target:.3f}[s{i}]")
        else:
            filters.append(f"[{i}:a]apad,atrim=0:{target:.3f}[s{i}]")

        concat_inputs.append(f"[s{i}]")

    if n > 1:
        filters.append(f"{''.join(concat_inputs)}concat=n={n}:v=0:a=1[outa]")
    else:
        filters.append(f"{concat_inputs[0]}anull[outa]")

    clip_idx = n
    input_args += ["-i", str(clip)]

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    cmd += input_args
    cmd += ["-filter_complex", ";".join(filters)]
    cmd += ["-map", f"{clip_idx}:v:0"]
    cmd += ["-map", "[outa]"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "23"]
    cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += ["-t", f"{clip_dur:.3f}"]
    cmd += [str(output)]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\\n{result.stderr[-1500:]}")

    return clip_dur, clip_dur, False
'''

s = s[:idx] + new_funcs + s[idx + len(marker):]
print("1/2 combine_sections + download_sections added")

# ---- 2. Modify process_job to detect TTS mode ----
old_block = '''    try:
        print(f"  \u2193 Downloading clip...")
        download(f"{API_BASE}/api/projects/{project_id}/download/clip", clip_path)
        print(f"    {clip_path.stat().st_size / (1024 * 1024):.2f} MB")

        print(f"  \u2193 Downloading narration...")
        download(f"{API_BASE}/api/projects/{project_id}/download/narration", narr_path)
        print(f"    {narr_path.stat().st_size / (1024 * 1024):.2f} MB")

        clip_dur, narr_dur, looped = combine(clip_path, narr_path, output_path)
        print(f"  \u2713 Combined \u2192 {output_path.stat().st_size / (1024 * 1024):.2f} MB")
        if looped:
            print(f"  \u26a0\ufe0f  Clip was looped ({clip_dur:.1f}s \u2192 {narr_dur:.1f}s)")
'''

new_block = '''    try:
        print(f"  \u2193 Downloading clip...")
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
            print(f"  \u2193 EXACT mode: {len(sections_meta)} sections to download...")
            sections_dir = job_dir / "sections"
            download_sections(project_id, sections_meta, sections_dir)
            print(f"    {len(sections_meta)} section MP3s downloaded")

            clip_dur, narr_dur, looped = combine_sections(
                clip_path, sections_meta, sections_dir, output_path
            )
            print(f"  \u2713 Combined (EXACT) \u2192 {output_path.stat().st_size / (1024 * 1024):.2f} MB")
        else:
            print(f"  \u2193 Downloading narration (single-file mode)...")
            download(f"{API_BASE}/api/projects/{project_id}/download/narration", narr_path)
            print(f"    {narr_path.stat().st_size / (1024 * 1024):.2f} MB")

            clip_dur, narr_dur, looped = combine(clip_path, narr_path, output_path)
            print(f"  \u2713 Combined (single-file) \u2192 {output_path.stat().st_size / (1024 * 1024):.2f} MB")
            if looped:
                print(f"  \u26a0\ufe0f  Clip was looped ({clip_dur:.1f}s \u2192 {narr_dur:.1f}s)")
'''

if old_block not in s:
    print("!! process_job block not found")
    print("   -- dumping lines 60-100 for inspection --")
    print("\n".join(s.split("\n")[60:100]))
    raise SystemExit(1)

s = s.replace(old_block, new_block, 1)
print("2/2 process_job updated to detect TTS mode")

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: worker.py updated for exact section combine, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
