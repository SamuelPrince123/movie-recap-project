from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

# 1. Update atempo caps
old1 = '''    ATEMPO_MIN = 0.85
    ATEMPO_MAX = 1.4'''

new1 = '''    ATEMPO_MIN = 0.9   # 10% slowdown max
    ATEMPO_MAX = 1.1   # 10% speedup max (user: "5-10% per scene, no more")'''

if old1 not in s:
    print("!! ATEMPO_MIN/MAX not found")
    raise SystemExit(1)
s = s.replace(old1, new1, 1)
print("1/2 atempo caps set to 0.9-1.1")

# 2. Short sections — natural speed (no slowdown), gap fill handles it
old2 = '''        else:
            # SHORT — atempo 0.85, then tiered gap fill
            atempo = ATEMPO_MIN
            stretched = actual / atempo'''

new2 = '''        else:
            # SHORT — atempo 1.0 (natural), tiered gap fill (silence / orig / ambient)
            atempo = 1.0
            stretched = actual / atempo'''

if old2 not in s:
    print("!! SHORT branch not found")
    raise SystemExit(1)
s = s.replace(old2, new2, 1)
print("2/2 short sections now use natural speed (1.0)")

p.write_text(s, encoding="utf-8")
print("SUCCESS: worker atempo caps + short-section logic updated")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
