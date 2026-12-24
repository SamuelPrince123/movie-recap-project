from pathlib import Path

p = Path("backend/app/music.py")
s = p.read_text(encoding="utf-8")

addition = '''

def derive_query(genres=None, themes=None, fallback="cinematic"):
    """Turn movie genres + storyline themes into a search query string."""
    genre_map = {
        "Action": "action epic",
        "Adventure": "adventure epic",
        "Animation": "fantasy orchestral",
        "Comedy": "light playful",
        "Crime": "tense suspense",
        "Documentary": "ambient peaceful",
        "Drama": "emotional cinematic",
        "Family": "warm uplifting",
        "Fantasy": "fantasy orchestral",
        "History": "epic historical",
        "Horror": "dark eerie",
        "Music": "instrumental",
        "Mystery": "mysterious suspense",
        "Romance": "romantic piano",
        "Science Fiction": "sci-fi ambient",
        "Thriller": "tense suspense",
        "War": "dramatic orchestral",
        "Western": "western folk",
    }
    theme_map = {
        "resilience": "heroic",
        "survival": "tense dramatic",
        "community": "warm emotional",
        "family": "emotional",
        "conflict": "tense",
        "war": "epic dramatic",
        "battle": "epic action",
        "mystery": "mysterious",
        "friendship": "uplifting",
        "love": "romantic",
        "loss": "sad emotional",
        "hope": "uplifting",
        "identity": "contemplative",
    }
    tokens = []
    for g in (genres or []):
        mapped = genre_map.get(g)
        if mapped:
            tokens.append(mapped)
    for t in (themes or []):
        t_lower = str(t).lower()
        for key, mapped in theme_map.items():
            if key in t_lower:
                tokens.append(mapped)
                break

    if not tokens:
        return fallback

    seen = set()
    unique = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            unique.append(tok)
    return " ".join(unique[:2])
'''

if "def derive_query(" in s:
    print("already has derive_query — skipping")
else:
    s = s.rstrip() + addition + "\n"
    p.write_text(s, encoding="utf-8")
    print("SUCCESS: derive_query added to music.py")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
