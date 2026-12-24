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

    ATEMPO_MIN = 0.85
    ATEMPO_MAX = 1.4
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
            # SHORT — atempo 0.85, then tiered gap fill
            atempo = ATEMPO_MIN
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
                print(f"    [{sec['order']}] SHORT ratio={ratio:.2f} -> atempo 0.85 + {gap_dur:.1f}s orig audio")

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
                print(f"    [{sec['order']}] SHORT ratio={ratio:.2f} -> atempo 0.85 + 7s orig + {gap_dur-7:.1f}s ambient")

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
        raise RuntimeError(f"FFmpeg failed:\\n{result.stderr[-1500:]}")

    return clip_dur, clip_dur, False'''

s = s[:start_idx] + new_func + s[end_full:]
p.write_text(s, encoding="utf-8")
print("SUCCESS: combine_sections v5 — atempo + tiered gap fill")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
