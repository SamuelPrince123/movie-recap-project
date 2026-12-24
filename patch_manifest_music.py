from pathlib import Path

p = Path("backend/app/manifest.py")
s = p.read_text(encoding="utf-8")

old = '''        videos.append({
            "project_id": p["project_id"],
            "movie_title": p["movie_title"],
            "title": p["title"],
            "description": p.get("description", ""),
            "video_url": url,
            "file_size_bytes": p.get("file_size_bytes"),
            "duration_seconds": p.get("duration_seconds"),
            "uploaded_at": p.get("uploaded_at"),
        })'''

new = '''        # Sign music candidate URLs (new feature)
        music = []
        for mc in (p.get("music_candidates") or []):
            try:
                music_url = generate_signed_url(mc["b2_key"])
                music.append({
                    "title": mc["title"],
                    "artist": mc["artist"],
                    "license": mc["license"],
                    "license_url": mc.get("license_url", ""),
                    "source": mc.get("source", ""),
                    "page": mc.get("page", ""),
                    "duration": mc.get("duration"),
                    "attribution": mc.get("attribution", ""),
                    "url": music_url,
                })
            except Exception as e:
                print(f"[manifest] music sign failed for {mc.get('b2_key')}: {e}", flush=True)

        videos.append({
            "project_id": p["project_id"],
            "movie_title": p["movie_title"],
            "title": p["title"],
            "description": p.get("description", ""),
            "video_url": url,
            "file_size_bytes": p.get("file_size_bytes"),
            "duration_seconds": p.get("duration_seconds"),
            "uploaded_at": p.get("uploaded_at"),
            "music_candidates": music,
        })'''

if old not in s:
    print("!! anchor not found")
    raise SystemExit(1)

s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("SUCCESS: manifest.py signs music candidate URLs")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax check PASSED")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
