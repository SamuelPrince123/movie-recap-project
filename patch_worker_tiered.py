from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

start_marker = 'def combine_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path):'
end_marker = '    return clip_dur, clip_dur, False'

start_idx = s.find(start_marker)
if start_idx == -1:
    print("!! combine_sections definition not found")
    raise SystemExit(1)

end_idx = s.find(end_marker, start_idx)
if end_idx == -1:
    print("!! combine_sections end not found")
    raise SystemExit(1)

end_full = end_idx + len(end_marker)

new_func = '''def combine_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path):
    """Exact-timing combine v4 — natural speed + tiered gap filling.

    Gap filling rules for short sections (actual < target):
      * gap < 4s     -> silence pad (short gaps feel jarring with audio)
      * gap 4-7s     -> original clip audio at full volume
      * gap > 7s     -> first 7s original audio at full volume,
                        remainder at 25% ambient (background, not dominant)

    Long sections (actual > target) -> natural speed + trim + fade (no atempo)
    Consistent voice speed everywhere.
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

    input_args = []
    filters = []
    concat_inputs = []

    short_gap_silence = 0
    short_gap_full = 0
    short_gap_ambient = 0
    long_trimmed = 0
    close_padded = 0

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

        if ratio > 1.05:
            # LONG: natural speed, trim + fade (no atempo)
            fade_start = max(0.0, target - 0.5)
            filters.append(
                f"[{i}:a]{AFMT},atrim=0:{target:.3f},"
                f"afade=t=out:st={fade_start:.3f}:d=0.5[s{i}]"
            )
            long_trimmed += 1

        elif ratio < 0.95:
            # SHORT: tiered gap filling
            gap_start = min(start + actual, clip_dur)
            gap_end = min(start + target, clip_dur)
            gap_dur = gap_end - gap_start

            if gap_dur < 4.0:
                # Tier 1: very short gap -> silence pad
                filters.append(f"[{i}:a]{AFMT},apad,atrim=0:{target:.3f}[s{i}]")
                short_gap_silence += 1

            elif gap_dur <= 7.0:
                # Tier 2: medium gap -> full original audio
                filters.append(f"[{i}:a]{AFMT},atrim=0:{actual:.3f}[n{i}]")
                filters.append(
                    f"[{n}:a]{AFMT},atrim={gap_start:.3f}:{gap_end:.3f},"
                    f"asetpts=PTS-STARTPTS[g{i}]"
                )
                filters.append(f"[n{i}][g{i}]concat=n=2:v=0:a=1[s{i}]")
                short_gap_full += 1

            else:
                # Tier 3: long gap -> 7s full + rest ambient 25%
                filters.append(f"[{i}:a]{AFMT},atrim=0:{actual:.3f}[n{i}]")
                filters.append(
                    f"[{n}:a]{AFMT},atrim={gap_start:.3f}:{gap_start+7:.3f},"
                    f"asetpts=PTS-STARTPTS[gf{i}]"
                )
                filters.append(
                    f"[{n}:a]{AFMT},atrim={gap_start+7:.3f}:{gap_end:.3f},"
                    f"asetpts=PTS-STARTPTS,volume=0.25[ga{i}]"
                )
                filters.append(f"[n{i}][gf{i}][ga{i}]concat=n=3:v=0:a=1[s{i}]")
                short_gap_ambient += 1

        else:
            # CLOSE to target (0.95 <= ratio <= 1.05)
            if actual < target:
                filters.append(f"[{i}:a]{AFMT},apad,atrim=0:{target:.3f}[s{i}]")
                close_padded += 1
            else:
                fade_start = max(0.0, target - 0.3)
                filters.append(
                    f"[{i}:a]{AFMT},atrim=0:{target:.3f},"
                    f"afade=t=out:st={fade_start:.3f}:d=0.3[s{i}]"
                )
                long_trimmed += 1

        concat_inputs.append(f"[s{i}]")

    if n > 1:
        filters.append(f"{''.join(concat_inputs)}concat=n={n}:v=0:a=1[outa]")
    else:
        filters.append(f"{concat_inputs[0]}anull[outa]")

    # Clip video input (last)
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

    print(f"    Gap <4s (silence pad): {short_gap_silence}")
    print(f"    Gap 4-7s (original audio full): {short_gap_full}")
    print(f"    Gap >7s (7s full + rest 25% ambient): {short_gap_ambient}")
    print(f"    Long sections trimmed: {long_trimmed}")
    print(f"    Close-to-target padded: {close_padded}")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\\n{result.stderr[-1500:]}")

    return clip_dur, clip_dur, False'''

s = s[:start_idx] + new_func + s[end_full:]
p.write_text(s, encoding="utf-8")
print("SUCCESS: combine_sections upgraded to tiered gap filling")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
