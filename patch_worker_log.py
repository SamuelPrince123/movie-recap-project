from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

changes = 0

# Fix 1: 3-7s tier log message
old1 = 'print(f"    [{sec[\'order\']}] SHORT ratio={ratio:.2f} -> atempo 0.85 + {gap_dur:.1f}s orig audio")'
new1 = 'print(f"    [{sec[\'order\']}] SHORT ratio={ratio:.2f} -> atempo {atempo:.2f} + {gap_dur:.1f}s orig audio")'
if old1 in s:
    s = s.replace(old1, new1, 1)
    changes += 1
    print("1/2 fixed 3-7s log (atempo now shows real value)")

# Fix 2: >7s tier log message
old2 = 'print(f"    [{sec[\'order\']}] SHORT ratio={ratio:.2f} -> atempo 0.85 + 7s orig + {gap_dur-7:.1f}s ambient")'
new2 = 'print(f"    [{sec[\'order\']}] SHORT ratio={ratio:.2f} -> atempo {atempo:.2f} + 7s orig + {gap_dur-7:.1f}s ambient")'
if old2 in s:
    s = s.replace(old2, new2, 1)
    changes += 1
    print("2/2 fixed >7s log (atempo now shows real value)")

if changes == 0:
    print("!! no log messages updated — anchors may have changed")
    raise SystemExit(1)

p.write_text(s, encoding="utf-8")
print(f"SUCCESS: {changes} log messages fixed")
