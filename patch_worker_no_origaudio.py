from pathlib import Path
import re

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")
changes = 0

# 1. ATEMPO_MAX → 1.2 (regex, handles 1.1 or 1.4 or any value)
s2 = re.sub(r'ATEMPO_MAX\s*=\s*[\d.]+', 'ATEMPO_MAX = 1.2', s)
if s2 != s:
    s = s2
    changes += 1
    print("1/4 ATEMPO_MAX set to 1.2")
else:
    print("!! 1/4 ATEMPO_MAX pattern not found")

# 2. Fix LONG log (hardcoded "atempo 1.4")
old_log = 'LONG ratio={ratio:.2f} -> atempo 1.4 + fade cut'
new_log = 'LONG ratio={ratio:.2f} -> atempo {atempo:.2f} + fade cut'
if old_log in s:
    s = s.replace(old_log, new_log, 1)
    changes += 1
    print("2/4 LONG log now shows real atempo")
else:
    print("  2/4 LONG log — pattern not found (may already be fixed)")

# 3. Replace the SHORT branch with silence-only (no orig audio)
lines = s.split('\n')
short_start = None
for i, line in enumerate(lines):
    if '# SHORT' in line:
        short_start = i - 1
        break

if short_start is None:
    print("!! 3/4 SHORT branch not found")
else:
    short_end = None
    for i in range(short_start, len(lines)):
        if 'concat_inputs.append' in lines[i]:
            short_end = i - 1
            while short_end > short_start and lines[short_end].strip() == '':
                short_end -= 1
            break
    if short_end is None:
        print("!! 3/4 Could not find end of SHORT branch")
    else:
        new_lines = [
            '        else:',
            '            # SHORT — natural narration + silence pad (NO orig audio)',
            '            atempo = 1.0',
            '            filters.append(',
            '                f"[{i}:a]{AFMT},atempo={atempo:.4f},apad,atrim=0:{target:.3f}[s{i}]"',
            '            )',
            '            gap_silence += 1',
            '            print(f"    [{sec[\'order\']}] SHORT ratio={ratio:.2f} -> atempo {atempo:.2f} + silence pad")',
        ]
        lines = lines[:short_start] + new_lines + lines[short_end + 1:]
        s = '\n'.join(lines)
        changes += 1
        print("3/4 SHORT branch replaced with silence-only")

# 4. Remove the clip_has_audio check (no longer needed — orig audio not used anywhere)
old_check = '''    # Check if clip has audio track (needed for tier 2/3 gap fill)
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
'''

if old_check in s:
    s = s.replace(old_check, '', 1)
    changes += 1
    print("4/4 clip_has_audio check removed")

print(f"\nTotal changes: {changes}")

if changes >= 3:
    p.write_text(s, encoding="utf-8")
    print("SUCCESS: worker updated — no orig audio + ATEMPO_MAX 1.2")
else:
    print("!! Too few changes — ABORTED. File not written.")
    raise SystemExit(1)

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
