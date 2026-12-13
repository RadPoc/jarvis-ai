"""
JARVIS — Real-Time Web Search Module (V0.4)

Provides live web research capabilities to feed fresh, grounded information to Gemini.
Features:
  - Primary search via DuckDuckGo Lite HTML parsing.
  - Secondary fallback via Wikipedia search API.
  - Clean extraction of title, snippet, and canonical URL.
  - Strict timeout and graceful error handling (never crashes the agent).
"""

import html
import logging
import re
from typing import Any
from urllib.parse import unquote
import httpx

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)


def _clean_text(raw_html: str) -> str:
    """Remove HTML tags and unescape HTML entities."""
    no_tags = re.sub(r"<[^>]+>", " ", raw_html)
    unescaped = html.unescape(no_tags)
    return " ".join(unescaped.split()).strip()


def _search_duckduckgo_lite(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Query DuckDuckGo Lite and parse search results."""
    url = "https://lite.duckduckgo.com/lite/"
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    data = {"q": query}

    with httpx.Client(timeout=8.0, follow_redirects=True) as client:
        res = client.post(url, data=data, headers=headers)
        if res.status_code != 200:
            logger.warning("DuckDuckGo Lite returned status %d", res.status_code)
            return []
        text = res.text

    results: list[dict[str, str]] = []

    # Find all result-link tags
    link_tags = re.findall(
        r"(<a[^>]+class=[\x27\x22]result-link[\x27\x22][^>]*>[\s\S]*?</a>)",
        text,
        re.IGNORECASE,
    )
    snippet_tags = re.findall(
        r"<td[^>]+class=[\x27\x22]result-snippet[\x27\x22][^>]*>([\s\S]*?)</td>",
        text,
        re.IGNORECASE,
    )

    limit = min(len(link_tags), len(snippet_tags), max_results)
    for i in range(limit):
        raw_elem = link_tags[i]
        raw_snippet = snippet_tags[i]

        # Extract href
        href_match = re.search(r'href=[\x27\x22]([^\x27\x22]+)[\x27\x22]', raw_elem, re.IGNORECASE)
        raw_url = href_match.group(1) if href_match else ""

        title = _clean_text(raw_elem)
        snippet = _clean_text(raw_snippet)

        # Decode DuckDuckGo redirection link
        clean_url = raw_url
        if "duckduckgo.com/l/?uddg=" in raw_url:
            match = re.search(r"uddg=([^&]+)", raw_url)
            if match:
                clean_url = unquote(match.group(1))

        if title and (snippet or clean_url):
            results.append({
                "title": title,
                "snippet": snippet,
                "url": clean_url,
            })

    return results


def _search_wikipedia(query: str, max_results: int = 3) -> list[dict[str, str]]:
    """Fallback search using Wikipedia API."""
    url = "https://fr.wikipedia.org/w/api.php"
    params: dict[str, Any] = {
        "action": "opensearch",
        "search": query,
        "limit": max_results,
        "namespace": 0,
        "format": "json",
    }
    headers = {"User-Agent": f"JARVIS-Assistant/0.4 ({USER_AGENT})"}

    with httpx.Client(timeout=6.0) as client:
        res = client.get(url, params=params, headers=headers)
        if res.status_code != 200:
            return []
        data = res.json()

        # format: [query, [titles], [descriptions], [urls]]
        if len(data) >= 4:
            titles = data[1]
            descriptions = data[2]
            urls = data[3]
            results = []
            for t, d, u in zip(titles, descriptions, urls):
                if t:
                    results.append({"title": t, "snippet": d or t, "url": u})
            return results
    return []


def search_web(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """
    Search the web for a given query and return a list of structured results.
    Each item contains 'title', 'snippet', and 'url'.
    Never throws an unhandled exception.
    """
    q = query.strip()
    if not q:
        return []

    logger.info("Performing web search for: '%s'", q)

    try:
        # Try primary search (DuckDuckGo Lite)
        results = _search_duckduckgo_lite(q, max_results=max_results)
        if results:
            logger.info("Web search succeeded with %d results via DuckDuckGo Lite", len(results))
            return results
    except Exception as exc:
        logger.warning("Primary web search failed for '%s': %s", q, exc)

    try:
        # Fallback search (Wikipedia)
        results = _search_wikipedia(q, max_results=max_results)
        if results:
            logger.info("Web search fallback succeeded with %d results via Wikipedia", len(results))
            return results
    except Exception as exc:
        logger.warning("Fallback web search failed for '%s': %s", q, exc)

    logger.info("No web search results could be retrieved for '%s'", q)
    return []
