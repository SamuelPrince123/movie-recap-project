"""Movie / TV research module — TMDB, OMDb, Wikipedia.

Supports both movies and TV miniseries/series.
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


def _parse_title(title: str):
    """Split 'Below (2026)' into ('Below', '2026')."""
    m = re.search(r"\((\d{4})\)", title)
    year = m.group(1) if m else None
    clean = re.sub(r"\s*\(\d{4}\)\s*", " ", title).strip()
    return clean, year


# ---------- TMDB ----------

def _tmdb_get(path, **params):
    params["api_key"] = TMDB_API_KEY
    r = requests.get(f"https://api.themoviedb.org/3{path}", params=params, timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    return r.json()


def _tmdb_search_movie(query, year=None):
    params = {"query": query, "language": "en-US"}
    if year:
        params["year"] = year
    results = _tmdb_get("/search/movie", **params).get("results", [])
    return results[0] if results else None


def _tmdb_search_tv(query, year=None):
    params = {"query": query, "language": "en-US"}
    if year:
        params["first_air_date_year"] = year
    results = _tmdb_get("/search/tv", **params).get("results", [])
    return results[0] if results else None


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
    return data


# ---------- Wikipedia ----------

def _extract_plot_section(full_text: str):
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


def _wikipedia_plot(query_variants):
    """Try each search query in order; return (plot_text, page_title)."""
    seen = set()
    for q in query_variants:
        results = _wikipedia_search(q)
        for res in results[:2]:
            page_title = res["title"]
            if page_title in seen:
                continue
            seen.add(page_title)
            text = _wikipedia_page_text(page_title)
            if not text:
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

    # TMDB — try movie first, then TV
    if not TMDB_API_KEY:
        result["unverified"].append("TMDB_API_KEY not set — skipping TMDB.")
    else:
        try:
            match = _tmdb_search_movie(clean_title, year)
            block = None
            if match:
                block = _tmdb_movie_block(match["id"])
                media_type = "movie"
            else:
                match = _tmdb_search_tv(clean_title, year)
                if match:
                    block = _tmdb_tv_block(match["id"])
                    media_type = "tv"
            if block:
                result["tmdb"] = block
                kind = "tv" if media_type == "tv" else "movie"
                result["sources"].append(
                    f"TMDB: https://www.themoviedb.org/{kind}/{block['tmdb_id']}"
                )
            else:
                result["unverified"].append(
                    f"TMDB: no movie or TV match for '{clean_title}' ({year or 'any year'})."
                )
        except Exception as e:
            result["unverified"].append(f"TMDB error: {e}")

    # OMDb — try the detected media type first, then the other one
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
            result["unverified"].append(f"OMDb: no match for '{clean_title}'.")
    except Exception as e:
        result["unverified"].append(f"OMDb error: {e}")

    # Wikipedia — try film, miniseries, TV series variants
    try:
        if media_type == "tv":
            variants = [
                f"{clean_title} miniseries",
                f"{clean_title} TV series",
                f"{clean_title} film",
            ]
        else:
            variants = [
                f"{clean_title} film",
                f"{clean_title} miniseries",
                f"{clean_title} TV series",
            ]
        plot, page_title = _wikipedia_plot(variants)
        if plot:
            result["wikipedia_plot"] = plot
            result["wikipedia_page"] = page_title
            result["sources"].append(
                f"Wikipedia: https://en.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
            )
        else:
            result["unverified"].append(
                f"Wikipedia: no plot section found (page: {page_title or 'none'})"
            )
    except Exception as e:
        result["unverified"].append(f"Wikipedia error: {e}")

    return result
