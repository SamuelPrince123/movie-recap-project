"""Movie / TV research module — TMDB, OMDb, Wikipedia.

Uses strict exact-title matching to avoid false positives
(e.g. searching "Below" should NOT match "Above & Below").
"""
import os
import re
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()
OMDB_API_KEY = os.getenv("OMDB_API_KEY", "").strip()

HTTP_TIMEOUT = 15


def _norm(s):
    """Lowercase + strip punctuation for comparison."""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _title_matches(query_title, result_title):
    """True if the result title matches the query after normalization."""
    return bool(query_title and result_title) and _norm(query_title) == _norm(result_title)


def _parse_title(title):
    """Split 'Below (2026)' into ('Below', '2026')."""
    m = re.search(r"\((\d{4})\)", title or "")
    year = m.group(1) if m else None
    clean = re.sub(r"\s*\(\d{4}\)\s*", " ", title or "").strip()
    return clean, year

def _year_matches(expect_year, result_date_str):
    """True if expect_year appears in the result's date string (e.g. '2026-10-08')."""
    if not expect_year or not result_date_str:
        return True
    return expect_year in str(result_date_str)


def _wikipedia_year_ok(text, page_title, expect_year):
    """True if the Wikipedia page appears to be about expect_year."""
    if not expect_year:
        return True
    m = re.search(r"\((\d{4})", page_title or "")
    if m:
        return m.group(1) == expect_year
    # No year in title — check the lead section for the expected year
    return expect_year in (text[:500] or "")



# ---------- TMDB ----------

def _tmdb_get(path, **params):
    params["api_key"] = TMDB_API_KEY
    r = requests.get(
        f"https://api.themoviedb.org/3{path}",
        params=params,
        timeout=HTTP_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def _tmdb_search_both(clean_title, year):
    """Search both movie and TV; return (match_dict, media_type) for best EXACT title match.

    Returns (None, None) if no exact match exists — better than returning
    "Above & Below" when the user searched "Below".
    """
    attempts = [year, None] if year else [None]

    for attempt_year in attempts:
        movie_params = {"query": clean_title, "language": "en-US"}
        tv_params = {"query": clean_title, "language": "en-US"}
        if attempt_year:
            movie_params["year"] = attempt_year
            tv_params["first_air_date_year"] = attempt_year

        movie_results = _tmdb_get("/search/movie", **movie_params).get("results", [])
        tv_results = _tmdb_get("/search/tv", **tv_params).get("results", [])

        movie_exact = [
            r for r in movie_results
            if _title_matches(clean_title, r.get("title", ""))
            and _year_matches(year, r.get("release_date", ""))
        ]
        tv_exact = [
            r for r in tv_results
            if _title_matches(clean_title, r.get("name", ""))
            and _year_matches(year, r.get("first_air_date", ""))
        ]

        # Prefer TV when both match (a title with a year hint usually means series)
        if tv_exact and movie_exact:
            return tv_exact[0], "tv"
        if tv_exact:
            return tv_exact[0], "tv"
        if movie_exact:
            return movie_exact[0], "movie"

    return None, None


def _tmdb_movie_block(movie_id):
    details = _tmdb_get(f"/movie/{movie_id}", language="en-US")
    credits = _tmdb_get(f"/movie/{movie_id}/credits")
    return {
        "media_type": "movie",
        "tmdb_id": movie_id,
        "title": details.get("title"),
        "overview": details.get("overview"),
        "release_date": details.get("release_date"),
        "runtime_minutes": details.get("runtime"),
        "rating": details.get("vote_average"),
        "genres": [g["name"] for g in details.get("genres", [])],
        "tagline": details.get("tagline"),
        "cast": [
            {"name": c["name"], "character": c.get("character")}
            for c in credits.get("cast", [])[:15]
        ],
        "director": [
            c["name"] for c in credits.get("crew", []) if c.get("job") == "Director"
        ],
    }


def _tmdb_tv_block(tv_id):
    details = _tmdb_get(f"/tv/{tv_id}", language="en-US")
    credits = _tmdb_get(f"/tv/{tv_id}/credits")
    run_times = details.get("episode_run_time") or []
    return {
        "media_type": "tv",
        "tmdb_id": tv_id,
        "title": details.get("name"),
        "overview": details.get("overview"),
        "release_date": details.get("first_air_date"),
        "runtime_minutes": run_times[0] if run_times else None,
        "rating": details.get("vote_average"),
        "genres": [g["name"] for g in details.get("genres", [])],
        "tagline": details.get("tagline"),
        "cast": [
            {"name": c["name"], "character": c.get("character")}
            for c in credits.get("cast", [])[:15]
        ],
        "director": [c["name"] for c in details.get("created_by", [])],
    }


# ---------- OMDb ----------

def _omdb_lookup(title, year=None, media_type=None):
    if not OMDB_API_KEY:
        return None
    params = {"apikey": OMDB_API_KEY, "t": title, "plot": "full"}
    if year:
        params["y"] = year
    if media_type in ("movie", "series"):
        params["type"] = media_type
    r = requests.get("https://www.omdbapi.com/", params=params, timeout=HTTP_TIMEOUT)
    data = r.json()
    if data.get("Response") == "False":
        return None
    # Strict title check
    if not _title_matches(title, data.get("Title", "")):
        return None
    return data


# ---------- Wikipedia ----------

def _extract_plot_section(full_text):
    pattern = r"==+\s*(Plot|Synopsis|Story|Plot summary|Premise)\s*==+"
    match = re.search(pattern, full_text, re.IGNORECASE)
    if not match:
        return None
    start = match.end()
    next_match = re.search(r"\n==+[^=]+==+", full_text[start:])
    plot = full_text[start : start + next_match.start()] if next_match else full_text[start:]
    plot = plot.strip()
    return plot[:6000] if plot else None


def _wikipedia_search(query):
    headers = {"User-Agent": "MovieRecapStudio/1.0 (personal project)"}
    r = requests.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
        },
        timeout=HTTP_TIMEOUT,
        headers=headers,
    )
    r.raise_for_status()
    return r.json().get("query", {}).get("search", [])


def _wikipedia_page_text(page_title):
    headers = {"User-Agent": "MovieRecapStudio/1.0 (personal project)"}
    r = requests.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "prop": "extracts",
            "explaintext": "1",
            "titles": page_title,
            "format": "json",
        },
        timeout=HTTP_TIMEOUT,
        headers=headers,
    )
    r.raise_for_status()
    pages = r.json().get("query", {}).get("pages", {})
    for _page_id, page in pages.items():
        text = page.get("extract", "")
        if text:
            return text
    return ""


def _wikipedia_page_title_matches(query_title, page_title):
    """Wikipedia titles often have disambiguators like 'Below (2002 film)'."""
    base = re.sub(r"\s*\(.*?\)\s*$", "", page_title or "").strip()
    return _title_matches(query_title, base)


def _wikipedia_plot(clean_title, year, media_type):
    """Try multiple searches; return (plot_text, page_title) or (None, None)."""
    variants = []
    if media_type == "tv":
        if year:
            variants.append(f"{clean_title} {year} TV series")
            variants.append(f"{clean_title} {year} miniseries")
        variants.append(f"{clean_title} TV series")
        variants.append(f"{clean_title} miniseries")
        variants.append(f"{clean_title} Netflix")
    else:
        if year:
            variants.append(f"{clean_title} {year} film")
        variants.append(f"{clean_title} film")
        if year:
            variants.append(f"{clean_title} {year} TV series")
        variants.append(f"{clean_title} TV series")

    seen = set()
    for q in variants:
        try:
            results = _wikipedia_search(q)
        except Exception:
            continue
        for res in results[:5]:
            page_title = res["title"]
            if page_title in seen:
                continue
            seen.add(page_title)
            if not _wikipedia_page_title_matches(clean_title, page_title):
                continue
            text = _wikipedia_page_text(page_title)
            if not text:
                continue
            if not _wikipedia_year_ok(text, page_title, year):
                continue
            plot = _extract_plot_section(text)
            if plot:
                return plot, page_title
    return None, None


# ---------- Public API ----------

def research_movie(title: str) -> dict:
    """Research a movie or TV miniseries across TMDB, OMDb, and Wikipedia."""
    clean_title, year = _parse_title(title)

    result = {
        "query_title": title,
        "clean_title": clean_title,
        "year": year,
        "tmdb": None,
        "omdb": None,
        "wikipedia_plot": None,
        "wikipedia_page": None,
        "sources": [],
        "unverified": [],
    }

    media_type = None

    # TMDB — strict exact-title search
    if not TMDB_API_KEY:
        result["unverified"].append("TMDB_API_KEY not set — skipping TMDB.")
    else:
        try:
            match, media_type = _tmdb_search_both(clean_title, year)
            if match and media_type == "tv":
                result["tmdb"] = _tmdb_tv_block(match["id"])
            elif match and media_type == "movie":
                result["tmdb"] = _tmdb_movie_block(match["id"])

            if result["tmdb"]:
                kind = "tv" if media_type == "tv" else "movie"
                result["sources"].append(
                    f"TMDB: https://www.themoviedb.org/{kind}/{result['tmdb']['tmdb_id']}"
                )
            else:
                result["unverified"].append(
                    f"TMDB: no exact title match for '{clean_title}' ({year or 'any year'})."
                )
        except Exception as e:
            result["unverified"].append(f"TMDB error: {e}")

    # OMDb — try the detected media type first, then the other
    try:
        if media_type == "tv":
            order = ["series", "movie"]
        elif media_type == "movie":
            order = ["movie", "series"]
        else:
            order = ["movie", "series"]

        omdb = None
        for t in order:
            omdb = _omdb_lookup(clean_title, year, t)
            if omdb:
                break
        if not omdb:
            omdb = _omdb_lookup(clean_title, year, None)

        if omdb:
            result["omdb"] = {
                "title": omdb.get("Title"),
                "year": omdb.get("Year"),
                "type": omdb.get("Type"),
                "plot": omdb.get("Plot"),
                "director": omdb.get("Director"),
                "actors": omdb.get("Actors"),
                "imdb_id": omdb.get("imdbID"),
            }
            if omdb.get("imdbID"):
                result["sources"].append(
                    f"OMDb / IMDb: https://www.imdb.com/title/{omdb['imdbID']}"
                )
        else:
            result["unverified"].append(f"OMDb: no exact match for '{clean_title}'.")
    except Exception as e:
        result["unverified"].append(f"OMDb error: {e}")

    # Wikipedia — strict title match too
    try:
        plot, page_title = _wikipedia_plot(clean_title, year, media_type)
        if plot:
            result["wikipedia_plot"] = plot
            result["wikipedia_page"] = page_title
            result["sources"].append(
                f"Wikipedia: https://en.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
            )
        else:
            result["unverified"].append(
                "Wikipedia: no plot section found with an exact title match."
            )
    except Exception as e:
        result["unverified"].append(f"Wikipedia error: {e}")

    return result
