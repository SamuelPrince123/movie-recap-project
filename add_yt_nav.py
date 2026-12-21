from pathlib import Path

page_files = list(Path("frontend/pages").glob("*.html"))
page_files.append(Path("frontend/index.html"))

for p in page_files:
    if not p.exists():
        continue
    s = p.read_text(encoding="utf-8")
    if "youtube.html" in s:
        print(f"already has youtube link: {p}")
        continue

    if p == Path("frontend/index.html"):
        needle = '<a href="pages/video.html">Video</a>'
        replacement = '<a href="pages/video.html">Video</a>\n      <a href="pages/youtube.html">YouTube</a>'
    else:
        needle = '<a href="video.html">Video</a>'
        replacement = '<a href="video.html">Video</a>\n      <a href="youtube.html">YouTube</a>'

    if needle not in s:
        print(f"!! needle not found in {p}")
        continue
    s = s.replace(needle, replacement, 1)
    p.write_text(s, encoding="utf-8")
    print(f"updated {p}")
