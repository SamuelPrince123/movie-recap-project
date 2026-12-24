from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

# Add the imbalance check + fallback right after sum_targets scaling
old = '''    # Safety net: if sum_targets differs from clip_dur by more than 5s,
    # scale ALL targets proportionally so the timeline matches the clip exactly.
    # This catches cases where Gemini wrote targets totaling more/less than
    # the real clip duration.
    if sum_targets > 0 and abs(sum_targets - clip_dur) > 5:
        scale = clip_dur / sum_targets
        print(f"    WARN: sum_targets ({sum_targets:.1f}s) vs clip ({clip_dur:.1f}s) -> SCALING all targets by {scale:.3f}")
        sections_meta = [
            {
                **sec,
                "target_duration_seconds": float(sec["target_duration_seconds"]) * scale,
                "target_start_seconds": float(sec.get("target_start_seconds", 0)) * scale,
            }
            for sec in sections_meta
        ]
        sum_targets = sum(float(s["target_duration_seconds"]) for s in sections_meta)
        print(f"    After scaling: sum_targets={sum_targets:.1f}s (should match clip {clip_dur:.1f}s)")'''

new = '''    # Safety net: if sum_targets differs from clip_dur by more than 5s,
    # scale ALL targets proportionally so the timeline matches the clip exactly.
    if sum_targets > 0 and abs(sum_targets - clip_dur) > 5:
        scale = clip_dur / sum_targets
        print(f"    WARN: sum_targets ({sum_targets:.1f}s) vs clip ({clip_dur:.1f}s) -> SCALING all targets by {scale:.3f}")
        sections_meta = [
            {
                **sec,
                "target_duration_seconds": float(sec["target_duration_seconds"]) * scale,
                "target_start_seconds": float(sec.get("target_start_seconds", 0)) * scale,
            }
            for sec in sections_meta
        ]
        sum_targets = sum(float(s["target_duration_seconds"]) for s in sections_meta)
        print(f"    After scaling: sum_targets={sum_targets:.1f}s (should match clip {clip_dur:.1f}s)")

    # ---- Fallback check: is the narration content actually close to clip length? ----
    total_actual = sum(float(sec["actual_duration_seconds"]) for sec in sections_meta)
    imbalanced_sections = []
    for sec in sections_meta:
        ratio = float(sec["actual_duration_seconds"]) / max(1.0, float(sec["target_duration_seconds"]))
        if ratio < 0.7 or ratio > 1.4:
            imbalanced_sections.append((sec["order"], ratio,
                                         float(sec["actual_duration_seconds"]),
                                         float(sec["target_duration_seconds"])))

    need_fallback = False
    fallback_reason = ""

    if total_actual < 0.85 * clip_dur:
        need_fallback = True
        fallback_reason = f"narration total {total_actual:.1f}s is only {total_actual/clip_dur*100:.0f}% of clip {clip_dur:.1f}s"
    elif imbalanced_sections:
        need_fallback = True
        fallback_reason = f"{len(imbalanced_sections)}/{n} sections are badly imbalanced"

    if need_fallback:
        print(f"    WARN: {fallback_reason}")
        if imbalanced_sections:
            for order, ratio, actual, target in imbalanced_sections[:5]:
                print(f"      section {order}: actual={actual:.1f}s target={target:.1f}s ratio={ratio:.2f}")
        print(f"    → FALLING BACK to SINGLE-FILE mode (concat sections, play from t=0, natural speed)")
        return combine_single_from_sections(clip, sections_meta, sections_dir, output, clip_dur)'''

if old not in s:
    print("!! anchor for scaling block not found")
    raise SystemExit(1)

s = s.replace(old, new, 1)
print("1/2 fallback check added")

# Add the combine_single_from_sections helper function before combine_sections
helper_marker = 'def combine_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path):'
helper = '''def combine_single_from_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path, clip_dur: float):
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


def combine_sections(clip: Path, sections_meta: list, sections_dir: Path, output: Path):'''

if helper_marker not in s:
    print("!! combine_sections definition not found")
    raise SystemExit(1)
s = s.replace(helper_marker, helper, 1)
print("2/2 combine_single_from_sections helper added")

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: worker has single-file fallback when sections are imbalanced, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
