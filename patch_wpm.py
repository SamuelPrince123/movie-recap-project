from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

changes = 0

# 1. Target word count line in clip_synced formatter
old1 = 'parts.append(f"Target word count: approximately {int(safe_target * 2.5)} words (~2.5 words/sec)")'
new1 = 'parts.append(f"Target word count: approximately {int(safe_target * 2.0)} words (~2.0 words/sec — Edge TTS real rate is ~120 wpm)")'
if old1 in s:
    s = s.replace(old1, new1, 1); changes += 1
    print("1/5 target word count line updated")

# 2. REQUIRED total words line
old2 = 'parts.append(f"  - REQUIRED total words: approximately {int(safe_target * 2.5)}")'
new2 = 'parts.append(f"  - REQUIRED total words: approximately {int(safe_target * 2.0)}")'
if old2 in s:
    s = s.replace(old2, new2, 1); changes += 1
    print("2/5 REQUIRED words line updated")

# 3. approx_duration_seconds guidance line
old3 = 'approx_duration_seconds should be your estimate of how long the\nnarration text will actually take to speak (150 wpm = 2.5 words/sec).'
new3 = 'approx_duration_seconds should be your estimate of how long the\nnarration text will actually take to speak (120 wpm = 2.0 words/sec —\nEdge TTS with en-CA-LiamNeural reads at ~120 wpm, NOT 150 wpm).'
if old3 in s:
    s = s.replace(old3, new3, 1); changes += 1
    print("3/5 approx_duration_seconds guidance updated")

# 4. full_movie "Duration: ~150 spoken words per minute" line
old4 = 'Duration: ~150 spoken words per minute. Round to nearest 5 seconds.'
new4 = 'Duration: ~120 spoken words per minute. Round to nearest 5 seconds.'
if old4 in s:
    s = s.replace(old4, new4, 1); changes += 1
    print("4/5 full_movie WPM updated")

# 5. Also update "155 words per minute" or "150 wpm" if any remain
import re
remaining = len(re.findall(r'150\s*(wpm|words per minute|spoken words)', s, re.IGNORECASE))
if remaining > 0:
    s = re.sub(r'150(\s*(?:wpm|words per minute|spoken words))', r'120\1', s, flags=re.IGNORECASE)
    changes += 1
    print(f"5/5 replaced {remaining} remaining '150' WPM references")

print(f"Total changes: {changes}")
if changes == 0:
    print("!! nothing changed — check file manually")
    raise SystemExit(1)

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: script_generator.py WPM estimate 150 → 120, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
