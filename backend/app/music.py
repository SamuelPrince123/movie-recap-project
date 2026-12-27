"""Background music finder — searches free music libraries.

Sources:
  - Incompetech (Kevin MacLeod) — CC BY, cached catalog, no rate limit
  - Openverse — CC0/CC BY, rate-limited (10/day anonymous search)
  - Internet Archive — CC0/CC BY netlabels
  - Local library (backend/music_library/) — user-curated manual downloads

Only returns CC0 / PDM / CC BY tracks — safe for monetised YouTube videos.
"""
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

import requests

from backend.app.music_history import get_usage

UA = {"User-Agent": "MovieRecapStudio/1.0 (personal video project)"}
MIN_SEC = 30
MAX_SEC = 900  # 15 min max

BACKEND_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BACKEND_DIR / "cache"
CACHE_DIR.mkdir(exist_ok=True)
INCOMPETECH_CACHE = CACHE_DIR / "incompetech_catalog.json"
INCOMPETECH_CACHE_MAX_AGE_DAYS = 30

MUSIC_LIBRARY = BACKEND_DIR / "music_library"
MUSIC_LIBRARY.mkdir(exist_ok=True)


def _http_get(url, **kw):
    headers = {**UA, **kw.pop("headers", {})}
    r = requests.get(url, headers=headers, timeout=40, **kw)
    r.raise_for_status()
    return r


def _license_name(text):
    """Return 'CC0', 'PDM', or 'CC BY' if allowed; else None."""
    t = (text or "").lower().strip()
    if "publicdomain/zero" in t or t.startswith("cc0") or t == "creative commons 0":
        return "CC0"
    if "publicdomain/mark" in t or t in ("pdm", "public domain"):
        return "PDM"
    if re.search(r"licenses/by/\d", t) or re.fullmatch(r"(cc[ -])?by([ -]\d\.\d)?|attribution", t):
        return "CC BY"
    return None


def _seconds(value):
    if value in (None, ""):
        return None
    try:
        total = 0.0
        for part in str(value).split(":"):
            total = total * 60 + float(part)
        return round(total)
    except (ValueError, TypeError):
        return None


def _make_track(source, title, artist, lic, url, page, duration=None, license_url=""):
    title = str(title or "Untitled").strip()
    artist = str(artist or "Unknown").strip()
    credit = f'"{title}" by {artist} ({lic}) {page}'
    if license_url:
        credit += f" | License: {license_url}"
    return {
        "source": source,
        "title": title,
        "artist": artist,
        "license": lic,
        "url": url,
        "page": page,
        "duration": duration,
        "attribution": credit,
        "license_url": license_url,
    }


# ---------- Sources ----------

def _incompetech_catalog():
    """Fetch + cache Incompetech catalog (list of dicts). Cached 30 days."""
    if INCOMPETECH_CACHE.exists():
        age_days = (time.time() - INCOMPETECH_CACHE.stat().st_mtime) / 86400
        if age_days < INCOMPETECH_CACHE_MAX_AGE_DAYS:
            try:
                return json.loads(INCOMPETECH_CACHE.read_text(encoding="utf-8"))
            except Exception:
                pass
    try:
        r = _http_get("https://incompetech.com/music/royalty-free/pieces.json")
        data = r.json()
        INCOMPETECH_CACHE.write_text(json.dumps(data), encoding="utf-8")
        return data
    except Exception as e:
        print(f"[music] incompetech catalog fetch failed: {e}", flush=True)
        if INCOMPETECH_CACHE.exists():
            try:
                return json.loads(INCOMPETECH_CACHE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return []


def _search_incompetech(query, limit=10):
    data = _incompetech_catalog()
    if not data:
        return []
    words = query.lower().split()
    scored = []
    for raw in data:
        p = {k.lower(): v for k, v in raw.items()}
        blob = " ".join(
            str(p.get(k, "")) for k in ("title", "feel", "description", "instruments")
        ).lower()
        score = sum(w in blob for w in words)
        if score and p.get("filename"):
            scored.append((score, p))
    scored.sort(key=lambda s: -s[0])
    # Take a wide pool of top-scoring matches, then shuffle for variety
    import random
    wide_pool = scored[:min(len(scored), max(limit * 5, 100))]
    random.shuffle(wide_pool)
    base = "https://incompetech.com/music/royalty-free/mp3-royaltyfree/"
    out = []
    for _, p in wide_pool[:limit]:
        title = p.get("title", "Untitled")
        t = _make_track(
            "Incompetech", title, "Kevin MacLeod", "CC BY",
            base + quote(p["filename"]),
            "https://incompetech.com",
            _seconds(p.get("length")),
        )
        t["attribution"] = (
            f'"{title}" Kevin MacLeod (incompetech.com)\n'
            "Licensed under Creative Commons: By Attribution 4.0\n"
            "https://creativecommons.org/licenses/by/4.0/"
        )
        out.append(t)
    return out


def _search_openverse(query, limit=10):
    token = os.getenv("OPENVERSE_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    params = {
        "q": query,
        "category": "music",
        "license": "cc0,pdm,by",
        "page_size": min(limit * 2, 20),
    }
    try:
        data = _http_get("https://api.openverse.org/v1/audio/", params=params, headers=headers).json()
    except Exception as e:
        print(f"[music] openverse failed: {e}", flush=True)
        return []
    out = []
    for x in data.get("results", []):
        lic = _license_name(x.get("license"))
        if not lic:
            continue
        ms = x.get("duration")
        duration = round(ms / 1000) if ms else None
        if duration and (duration < MIN_SEC or duration > MAX_SEC):
            continue
        url = x.get("url")
        if not url:
            continue
        out.append(_make_track(
            f"Openverse/{x.get('source', '?')}",
            x.get("title"), x.get("creator"), lic,
            url, x.get("foreign_landing_url", ""),
            duration, x.get("license_url", ""),
        ))
        if len(out) >= limit:
            break
    return out


def _search_ia(query, limit=5):
    params = {
        "q": f"({query}) AND mediatype:audio AND collection:netlabels AND licenseurl:*",
        "fl[]": ["identifier", "title", "creator", "licenseurl"],
        "rows": 30,
        "output": "json",
    }
    try:
        docs = (
            _http_get("https://archive.org/advancedsearch.php", params=params)
            .json().get("response", {}).get("docs", [])
        )
    except Exception as e:
        print(f"[music] internet archive search failed: {e}", flush=True)
        return []
    out = []
    for d in docs:
        lic = _license_name(d.get("licenseurl"))
        if not lic:
            continue
        ident = d.get("identifier")
        if not ident:
            continue
        try:
            files = _http_get(f"https://archive.org/metadata/{ident}").json().get("files", [])
        except Exception:
            continue
        mp3 = next((f for f in files if f.get("name", "").lower().endswith(".mp3")), None)
        if not mp3:
            continue
        artist = mp3.get("artist") or d.get("creator")
        if isinstance(artist, list):
            artist = ", ".join(artist)
        duration = _seconds(mp3.get("length"))
        if duration and (duration < MIN_SEC or duration > MAX_SEC):
            continue
        out.append(_make_track(
            "Internet Archive",
            mp3.get("title") or d.get("title"),
            artist, lic,
            f"https://archive.org/download/{ident}/{quote(mp3['name'])}",
            f"https://archive.org/details/{ident}",
            duration, d.get("licenseurl", ""),
        ))
        if len(out) >= limit:
            break
    return out


def _search_local(query, limit=10):
    """User-curated tracks in backend/music_library/ (gitignored)."""
    out = []
    for f in sorted(MUSIC_LIBRARY.rglob("*")):
        if f.suffix.lower() not in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
            continue
        side = f.with_suffix(".json")
        meta = json.loads(side.read_text(encoding="utf-8")) if side.exists() else {}
        out.append(_make_track(
            "My library",
            f.stem, meta.get("artist", "Unknown"),
            meta.get("license", "check yourself"),
            f.resolve().as_uri(),
            f.resolve().as_uri(),
        ))
        if len(out) >= limit:
            break
    return out


# ---------- Public API ----------

def find_music(query, limit=6):
    """Search across sources and return up to `limit` unique tracks.

    Variety strategy:
      - Fetch wide pool (5x more candidates)
      - Randomize within each source's matching results
      - Prefer tracks NEVER used before (via music_history)
      - Fill remaining slots with least-recently-used tracks
    """
    import random
    results = []
    seen = set()

    def add(tracks):
        for t in tracks:
            key = (t["title"].lower(), t["artist"].lower())
            if key not in seen and t.get("url"):
                seen.add(key)
                results.append(t)

    # Fetch wide pool — gives real choice
    fetch_n = limit * 5
    local = _search_local(query, limit=fetch_n)
    incompetech = _search_incompetech(query, limit=fetch_n * 4)
    openverse = _search_openverse(query, limit=fetch_n)
    archive = _search_ia(query, limit=fetch_n)

    # Interleave (local first, then round-robin)
    add(local)
    pools = [incompetech, openverse, archive]
    while any(pools) and len(results) < limit * fetch_n * 2:
        for pool in pools:
            if pool:
                add([pool.pop(0)])

    # Duration filter
    results = [
        t for t in results
        if t.get("duration") is None or MIN_SEC <= t["duration"] <= MAX_SEC
    ]

    if not results:
        return []

    # Prefer unused tracks — separate into fresh + used buckets
    fresh = []
    used = []
    for t in results:
        usage = get_usage(track_cache_key(t))
        if usage:
            used.append((t, usage.get("use_count", 0)))
        else:
            fresh.append(t)

    # Shuffle fresh, sort used by use_count (least used first)
    random.shuffle(fresh)
    used.sort(key=lambda x: x[1])
    used_tracks = [t for t, _ in used]

    # Take from fresh first, fill with least-used if needed
    final = fresh[:limit]
    if len(final) < limit:
        final.extend(used_tracks[:limit - len(final)])

    return final[:limit]


def download_track(track, output_path):
    """Download a track's audio to disk. Returns output_path."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    url = track["url"]
    if url.startswith("file://"):
        import shutil
        src = url.replace("file:///", "").replace("file://", "")
        shutil.copy(src, output_path)
        return output_path
    r = _http_get(url, stream=True, headers={"Referer": track.get("page", "")})
    ctype = r.headers.get("content-type", "").lower()
    if "text/html" in ctype:
        raise RuntimeError("Got HTML instead of audio")
    with open(output_path, "wb") as f:
        for chunk in r.iter_content(65536):
            f.write(chunk)
    return output_path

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

def track_cache_key(track: dict) -> str:
    """Deterministic B2 cache key for a track.

    Same (title|artist|license) always produces the same key -> safe to reuse
    across projects without re-downloading.
    """
    import hashlib
    basis = f"{track.get('title', '')}|{track.get('artist', '')}|{track.get('license', '')}"
    h = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]
    return f"music/_cache/{h}.mp3"

