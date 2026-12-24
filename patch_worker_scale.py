from pathlib import Path

p = Path("local-processor/worker.py")
s = p.read_text(encoding="utf-8")

old = '''    sum_targets = sum(float(s["target_duration_seconds"]) for s in sections_meta)
    print(f"    EXACT mode: {n} sections, sum_targets={sum_targets:.1f}s, clip={clip_dur:.1f}s")
    if abs(sum_targets - clip_dur) > 2:
        print(f"    WARN: sum_targets ({sum_targets:.1f}s) differs from clip ({clip_dur:.1f}s) by {abs(sum_targets - clip_dur):.1f}s")'''

new = '''    sum_targets = sum(float(s["target_duration_seconds"]) for s in sections_meta)
    print(f"    EXACT mode: {n} sections, sum_targets={sum_targets:.1f}s, clip={clip_dur:.1f}s")

    # Safety net: if sum_targets differs from clip_dur by more than 5s,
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

if old not in s:
    print("!! sum_targets warn block not found")
    print("   -- searching for alternative --")
    if "sum_targets" in s:
        # Show context
        idx = s.find("sum_targets")
        print("Context:", s[max(0,idx-100):idx+300])
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: worker now SCALES targets when sum != clip")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
