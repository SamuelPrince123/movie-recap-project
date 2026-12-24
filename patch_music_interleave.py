from pathlib import Path

p = Path("backend/app/music.py")
s = p.read_text(encoding="utf-8")

old = '''    # Priority: local library first, then Incompetech (unlimited cache), then Openverse, then IA
    add(_search_local(query, limit=limit))
    add(_search_incompetech(query, limit=limit * 2))
    add(_search_openverse(query, limit=limit))
    add(_search_ia(query, limit=limit))'''

new = '''    # Round-robin across sources so the result set has variety
    local = _search_local(query, limit=limit)
    incompetech = _search_incompetech(query, limit=limit * 2)
    openverse = _search_openverse(query, limit=limit)
    archive = _search_ia(query, limit=limit)

    # Interleave: local first (user-curated), then alternate Incompetech + Openverse + IA
    add(local)
    pools = [incompetech, openverse, archive]
    while any(pools) and len(results) < limit * 2:
        for pool in pools:
            if pool:
                add([pool.pop(0)])'''

if old not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: sources interleaved for variety")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
