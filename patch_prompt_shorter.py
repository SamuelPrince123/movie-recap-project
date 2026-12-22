from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

# Add safe_target variable right after clip_total is computed
old = '''    clip_total = 0
    for s in scenes:
        end = int(s.get("approx_end_seconds", 0) or 0)
        clip_total = max(clip_total, end)

    sum_of_scenes = sum('''

new = '''    clip_total = 0
    for s in scenes:
        end = int(s.get("approx_end_seconds", 0) or 0)
        clip_total = max(clip_total, end)

    # Target 5 seconds SHORTER than the clip so TTS never overshoots (no loop)
    safe_target = max(1, clip_total - 5)

    sum_of_scenes = sum('''

if old not in s:
    print("!! anchor 1 not found")
    raise SystemExit(1)
s = s.replace(old, new, 1)
print("1/4 safe_target variable added")

# Replace target lines to use safe_target
repls = [
    ('parts.append(f"TARGET NARRATION DURATION: {clip_total}s (must match the clip)")',
     'parts.append(f"TARGET NARRATION DURATION: {safe_target}s (5 seconds SHORTER than the clip)")'),
    ('parts.append(f"Target word count: approximately {int(clip_total * 2.5)} words (~2.5 words/sec)")',
     'parts.append(f"Target word count: approximately {int(safe_target * 2.5)} words (~2.5 words/sec)")'),
    ('parts.append(f"  - REQUIRED total narration duration: {clip_total}s")',
     'parts.append(f"  - REQUIRED total narration duration: {safe_target}s (5 seconds SHORTER than the clip)")'),
    ('parts.append(f"  - REQUIRED total words: approximately {int(clip_total * 2.5)}")',
     'parts.append(f"  - REQUIRED total words: approximately {int(safe_target * 2.5)}")'),
    ('parts.append(f"  - DO NOT scale to the sum of scenes ({sum_of_scenes}s) - use the full {clip_total}s")',
     'parts.append(f"  - DO NOT scale to the sum of scenes ({sum_of_scenes}s) - use the full {safe_target}s")'),
]

for i, (old_line, new_line) in enumerate(repls, start=2):
    if old_line not in s:
        print(f"!! replacement {i} not found")
        raise SystemExit(1)
    s = s.replace(old_line, new_line, 1)

print("2/4 target lines updated to use safe_target")

# Update the prompt timing rules
old_rule1 = '1. TOTAL NARRATION MUST EQUAL approximately CLIP TOTAL DURATION (in seconds).'
new_rule1 = '''1. TOTAL NARRATION MUST BE 5 SECONDS SHORTER THAN CLIP TOTAL DURATION
   (e.g. clip 180s -> narration ~175s). This gives a safety margin so the
   TTS engine never overshoots and the video never loops.'''

if old_rule1 not in s:
    print("!! rule 1 not found")
    raise SystemExit(1)
s = s.replace(old_rule1, new_rule1, 1)

old_rule5 = '''5. The sum of all section approx_duration_seconds MUST equal approximately
   CLIP TOTAL DURATION.'''
new_rule5 = '''5. The sum of all section approx_duration_seconds MUST equal approximately
   CLIP TOTAL DURATION MINUS 5 SECONDS.'''

if old_rule5 not in s:
    print("!! rule 5 not found")
    raise SystemExit(1)
s = s.replace(old_rule5, new_rule5, 1)
print("3/4 prompt timing rules updated")

p.write_text(s, encoding="utf-8")
print("4/4 script_generator.py saved")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: prompt targets clip - 5 seconds")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
