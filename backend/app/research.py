"""Movie research module — TMDB, OMDb, Wikipedia."""
import os
import re
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()
OMDB_API_KEY = os.getenv("OMDB_API_KEY", "").strip()

HTTP_TIMEOUT = 15


def _tmdb_search(title: str):
    r = requests.get(
        "https://api.themoviedb.org/3/search/movie",
        params={"api_key": TMDB_API_KEY, "query": title, "language": "en-US"},
        timeout=HTTP_TIMEOUT,
    )
    r.raise_for_status()
    results = r.json().get("results", [])
    return results[0] if results else None


def _tmdb_details(movie_id: int):
    r = requests.get(
        f"https://api.themoviedb.org/3/movie/{movie_id}",
        params={"api_key": TMDB_API_KEY, "language": "en-US"},
        timeout=HTTP_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def _tmdb_credits(movie_id: int):
    r = requests.get(
        f"https://api.themoviedb.org/3/movie/{movie_id}/credits",
        params={"api_key": TMDB_API_KEY},
        timeout=HTTP_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def _omdb_lookup(title: str):
    if not OMDB_API_KEY:
        return None
    r = requests.get(
        "https://www.omdbapi.com/",
        params={"apikey": OMDB_API_KEY, "t": title, "plot": "full"},
        timeout=HTTP_TIMEOUT,
    )
    data = r.json()
    if data.get("Response") == "False":
        return None
    return data


def _extract_plot_section(full_text: str):
    pattern = r"==+\s*(Plot|Synopsis|Story|Plot summary)\s*==+"
    match = re.search(pattern, full_text, re.IGNORECASE)
    if not match:
        return None
    start = match.end()
    next_match = re.search(r"\n==+[^=]+==+", full_text[start:])
    plot = full_text[start : start + next_match.start()] if next_match else full_text[start:]
    plot = plot.strip()
    return plot[:6000] if plot else None


def _wikipedia_plot(title: str):
    headers = {"User-Agent": "MovieRecapStudio/1.0 (personal project)"}

    r = requests.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": f"{title} film",
            "format": "json",
        },
        timeout=HTTP_TIMEOUT,
        headers=headers,
    )
    r.raise_for_status()
    results = r.json().get("query", {}).get("search", [])
    if not results:
        return None, None
    page_title = results[0]["title"]

    r2 = requests.get(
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
    r2.raise_for_status()
    pages = r2.json().get("query", {}).get("pages", {})
    for _page_id, page in pages.items():
        text = page.get("extract", "")
        if text:
            return _extract_plot_section(text), page_title
    return None, page_title


def research_movie(title: str) -> dict:
    result = {
        "query_title": title,
        "tmdb": None,
        "omdb": None,
        "wikipedia_plot": None,
        "wikipedia_page": None,
        "sources": [],
        "unverified": [],
    }

    if not TMDB_API_KEY:
        result["unverified"].append("TMDB_API_KEY not set — skipping TMDB.")
    else:
        try:
            match = _tmdb_search(title)
            if not match:
                result["unverified"].append(f"TMDB: no match for '{title}'.")
            else:
                details = _tmdb_details(match["id"])
                credits = _tmdb_credits(match["id"])
                result["tmdb"] = {
                    "tmdb_id": match["id"],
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
                        c["name"] for c in credits.get("crew", [])
                        if c.get("job") == "Director"
                    ],
                }
                result["sources"].append(
                    f"TMDB: https://www.themoviedb.org/movie/{match['id']}"
                )
        except Exception as e:
            result["unverified"].append(f"TMDB error: {e}")

    try:
        omdb = _omdb_lookup(title)
        if omdb:
            result["omdb"] = {
                "title": omdb.get("Title"),
                "year": omdb.get("Year"),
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
            result["unverified"].append(f"OMDb: no match for '{title}'.")
    except Exception as e:
        result["unverified"].append(f"OMDb error: {e}")

    try:
        plot, page_title = _wikipedia_plot(title)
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
