from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")

# The current logic uses the script duration to build "… in X Minutes".
# Change it to just "Title — Full Movie Recap" regardless of duration.
old = '''    if script and script.get("estimated_total_duration_seconds"):
        mins = round(script["estimated_total_duration_seconds"] / 60)
        title = f"{project.movie_title} \\u2014 Full Movie Recap in {mins} Minutes"
    else:
        title = f"{project.movie_title} \\u2014 Full Movie Recap"'''

new = '''    # Simple title — just the movie name + "Full Movie Recap"
    # (no "in X Minutes" — the clip length doesn't need to be advertised)
    title = f"{project.movie_title} \\u2014 Full Movie Recap"'''

if old not in s:
    print("!! title logic block not found")
    print("   -- searching for alternative --")
    # try to find it with a looser search
    import re
    m = re.search(r'    if script and script\.get\("estimated_total_duration_seconds"\):.*?title = f"\{project\.movie_title\}[^\n]*\n    else:\n        title = f"\{project\.movie_title\}[^\n]*', s, re.DOTALL)
    if m:
        s = s[:m.start()] + '    # Simple title — just the movie name + "Full Movie Recap"\n    title = f"{project.movie_title} \\u2014 Full Movie Recap"' + s[m.end():]
        p.write_text(s, encoding="utf-8")
        print("SUCCESS: title logic simplified (via regex)")
    else:
        print("!! could not find title block — paste the surrounding lines")
        raise SystemExit(1)
else:
    s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print("SUCCESS: title logic simplified")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
