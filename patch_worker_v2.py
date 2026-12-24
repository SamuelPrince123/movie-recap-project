from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

old = '''        if actual > target * 1.03:
            atempo = actual / target
            if atempo > 1.2:
                atempo = 1.2
                print(f"    WARN: section {sec['order']} atempo capped at 1.2 (actual/target={actual/target:.2f})")
            filters.append(f"[{i}:a]atempo={atempo:.4f},apad,atrim=0:{target:.3f}[s{i}]")
        else:
            filters.append(f"[{i}:a]apad,atrim=0:{target:.3f}[s{i}]")'''

new = '''        # B1-exact v2: widen atempo range + graceful fade on extreme cuts
        # - ratio in [0.85, 1.4]  -> atempo fits perfectly (no cut, no pad)
        # - ratio > 1.4           -> atempo capped at 1.4 + atrim cut + 0.8s fade-out
        # - ratio < 0.85          -> atempo floored at 0.85 + apad silence (rare)
        ratio = actual / target
        ATEMPO_MIN = 0.85
        ATEMPO_MAX = 1.4
        atempo = min(max(ratio, ATEMPO_MIN), ATEMPO_MAX)

        if ratio > ATEMPO_MAX:
            print(f"    WARN: section {sec['order']} too long ({actual:.1f}s vs {target:.1f}s target), atempo {ATEMPO_MAX} + fade cut")
            fade_start = max(0.0, target - 0.8)
            filters.append(
                f"[{i}:a]atempo={atempo:.4f},atrim=0:{target:.3f},"
                f"afade=t=out:st={fade_start:.3f}:d=0.8[s{i}]"
            )
        elif ratio < ATEMPO_MIN:
            print(f"    WARN: section {sec['order']} too short ({actual:.1f}s vs {target:.1f}s target), atempo {ATEMPO_MIN} + pad")
            filters.append(f"[{i}:a]atempo={atempo:.4f},apad,atrim=0:{target:.3f}[s{i}]")
        else:
            # In range — atempo fits perfectly
            filters.append(f"[{i}:a]atempo={atempo:.4f},apad,atrim=0:{target:.3f}[s{i}]")'''

if old not in s:
    print("!! anchor not found — paste the block around 'atempo = actual / target'")
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: worker.py updated with widened atempo + fade on cut")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
