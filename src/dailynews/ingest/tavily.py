from __future__ import annotations

from dataclasses import dataclass
import json
import sys
from typing import Any
from urllib import error, request

from dailynews.core.retry import http_error_body, truncate, with_retries
from dailynews.ingest.rss import normalize_date


TAVILY_SEARCH_URL = "https://api.tavily.com/search"
TAVILY_API_KEY_ENV = "TAVILY_API_KEY"
# The free tier is 1000 credits a month and a basic search costs 1 credit.
MAX_SEARCHES_PER_RUN = 15


@dataclass(frozen=True, slots=True)
class TavilyQuery:
    query: str
    max_items: int
    topic: str = "general"
    include_domains: tuple[str, ...] = ()


def fetch_tavily_records(
    queries: tuple[TavilyQuery, ...], *, api_key: str, timeout: int = 30
) -> tuple[list[dict[str, Any]], str]:
    """Run each query; a failing query is skipped unless all fail. Also returns a note on failed queries."""
    records: list[dict[str, Any]] = []
    failures: list[str] = []
    credits = 0
    for query in queries:
        try:
            response = _search(query, api_key=api_key, timeout=timeout)
        except Exception as exc:
            message = truncate(str(exc))
            print(f"Tavily query '{query.query}' failed: {message}", file=sys.stderr)
            failures.append(message)
            continue
        credits += _credits(response)
        records.extend(_records(response))
    print(f"Tavily: {len(queries) - len(failures)}/{len(queries)} searches ok, {credits} credits used")
    if failures and len(failures) == len(queries):
        raise RuntimeError(f"All Tavily searches failed; last error: {failures[-1]}")
    warning = f"{len(failures)}/{len(queries)} searches failed: {failures[-1]}" if failures else ""
    return records, warning


def _credits(response: dict[str, Any]) -> int:
    usage = response.get("usage")
    try:
        return int(usage.get("credits", 1)) if isinstance(usage, dict) else 1
    except (TypeError, ValueError):
        return 1


def _search(query: TavilyQuery, *, api_key: str, timeout: int) -> dict[str, Any]:
    body = {
        "query": query.query,
        "search_depth": "basic",
        "topic": query.topic,
        "time_range": "day",
        "max_results": query.max_items,
        "include_published_date": True,
        "include_usage": True,
    }
    if query.include_domains:
        body["include_domains"] = list(query.include_domains)
    search_request = request.Request(
        TAVILY_SEARCH_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "DNA-DailyNewsAgent/2",
        },
        method="POST",
    )

    def search() -> dict[str, Any]:
        with request.urlopen(search_request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        return with_retries(search, label=f"Tavily '{query.query}'")
    except error.HTTPError as exc:
        raise RuntimeError(f"Tavily request failed: {http_error_body(exc)}") from exc
    except TimeoutError as exc:
        raise RuntimeError(f"Tavily request timed out after {timeout}s") from exc


def _records(response: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "title": result.get("title", ""),
            "url": result.get("url", ""),
            "summary": result.get("content", ""),
            "published_at": normalize_date(result.get("published_date") or ""),
        }
        for result in response.get("results", [])
    ]
