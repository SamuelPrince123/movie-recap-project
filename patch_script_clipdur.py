from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

# 1. Change _format_clip_scenes_for_prompt to accept clip_duration + scale scenes if needed
old_sig = 'def _format_clip_scenes_for_prompt(analysis: dict, storyline: dict) -> str:'
new_sig = 'def _format_clip_scenes_for_prompt(analysis: dict, storyline: dict, clip_duration: float = None) -> str:'

if old_sig not in s:
    print("!! function signature not found")
    raise SystemExit(1)
s = s.replace(old_sig, new_sig, 1)
print("1/4 _format_clip_scenes_for_prompt signature updated")

# 2. Change clip_total computation to use clip_duration if provided + scale scenes
old_calc = '''    clip_total = 0
    for s in scenes:
        end = int(s.get("approx_end_seconds", 0) or 0)
        clip_total = max(clip_total, end)

    # EXACT mode: sections tile the full clip duration, no safety buffer needed
    safe_target = clip_total'''

new_calc = '''    # Compute scene-based total as a sanity check
    scene_max_end = 0
    for s in scenes:
        end = int(s.get("approx_end_seconds", 0) or 0)
        scene_max_end = max(scene_max_end, end)

    # Authoritative duration: use ffprobe-measured clip_duration if provided
    if clip_duration and clip_duration > 0:
        clip_total = clip_duration
        # If scene timestamps exceed the real clip (bad analysis), scale them down
        if scene_max_end > clip_duration + 2:
            scale = clip_duration / scene_max_end
            print(f"[prompt] WARNING: scene timestamps end at {scene_max_end}s but real clip is {clip_duration:.1f}s — scaling by {scale:.3f}", flush=True)
            scenes = [
                {
                    **s,
                    "approx_start_seconds": int(round((s.get("approx_start_seconds", 0) or 0) * scale)),
                    "approx_end_seconds": int(round((s.get("approx_end_seconds", 0) or 0) * scale)),
                }
                for s in scenes
            ]
    else:
        # No ffprobe data — fall back to scene-based total (old behavior)
        clip_total = scene_max_end
        print(f"[prompt] WARNING: no clip_duration provided — using scene-based total {clip_total}s", flush=True)

    # EXACT mode: sections tile the full clip duration
    safe_target = clip_total'''

if old_calc not in s:
    print("!! clip_total block not found")
    raise SystemExit(1)
s = s.replace(old_calc, new_calc, 1)
print("2/4 clip_total uses ffprobe value + scales scenes if needed")

# 3. Change generate_script signature to accept clip_duration
old_gen_sig = 'def generate_script(storyline: dict, analysis: dict = None, mode: str = "full_movie") -> dict:'
new_gen_sig = 'def generate_script(storyline: dict, analysis: dict = None, mode: str = "full_movie", clip_duration: float = None) -> dict:'

if old_gen_sig not in s:
    print("!! generate_script signature not found")
    raise SystemExit(1)
s = s.replace(old_gen_sig, new_gen_sig, 1)
print("3/4 generate_script signature updated")

# 4. Pass clip_duration to _format_clip_scenes_for_prompt
old_call = '        context = _format_clip_scenes_for_prompt(analysis, storyline)'
new_call = '        context = _format_clip_scenes_for_prompt(analysis, storyline, clip_duration=clip_duration)'

if old_call not in s:
    print("!! call to _format_clip_scenes_for_prompt not found")
    raise SystemExit(1)
s = s.replace(old_call, new_call, 1)
print("4/4 clip_duration passed through to formatter")

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: script_generator.py accepts clip_duration, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
