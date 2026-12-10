from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import sys
import time

from dailynews.core.models import NormalizedItem
from dailynews.core.pipeline import DEFAULT_MAX_SELECTED, SourceCaps
from dailynews.core.retry import truncate
from dailynews.core.stats import SourceStat
from dailynews.ingest.agentmail import fetch_messages
from dailynews.ingest.rss import fetch_rss_items
from dailynews.ingest.rsshub import (
    DEFAULT_RSSHUB_IMAGE,
    DEFAULT_RSSHUB_PORT,
    rsshub_route_url,
    temporary_rsshub,
)
from dailynews.ingest.tavily import (
    MAX_SEARCHES_PER_RUN,
    TAVILY_API_KEY_ENV,
    TavilyQuery,
    fetch_tavily_records,
)
from dailynews.normalize.items import normalize_records


@dataclass(frozen=True, slots=True)
class SourceConfig:
    id: str
    type: str
    name: str
    url: str = ""
    enabled: bool = True
    max_items: int = 50
    max_selected: int = DEFAULT_MAX_SELECTED
    timeout: int = 30
    exclude_subject_prefixes: tuple[str, ...] = ()
    queries: tuple[TavilyQuery, ...] = ()


def load_sources(path: str) -> list[SourceConfig]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    raw_sources = payload.get("sources", []) if isinstance(payload, dict) else []
    sources = [
        SourceConfig(
            id=str(item.get("id", "")).strip(),
            type=str(item.get("type", "")).strip(),
            name=str(item.get("name", "")).strip(),
            url=str(item.get("url", "")).strip(),
            enabled=bool(item.get("enabled", True)),
            max_items=int(item.get("max_items", item.get("limit", 50))),
            max_selected=int(item.get("max_selected", DEFAULT_MAX_SELECTED)),
            timeout=int(item.get("timeout", 30)),
            exclude_subject_prefixes=tuple(
                str(prefix).strip().lower()
                for prefix in item.get("exclude_subject_prefixes", [])
                if str(prefix).strip()
            ),
            queries=tuple(
                TavilyQuery(
                    query=str(query["query"]).strip(),
                    max_items=int(query["max_items"]),
                    topic=str(query.get("topic", "general")),
                    include_domains=tuple(
                        str(domain)
                        for domain in query.get("include_domains", item.get("include_domains", []))
                    ),
                )
                for query in item.get("queries", [])
            ),
        )
        for item in raw_sources
        if isinstance(item, dict) and str(item.get("id", "")).strip()
    ]
    searches = sum(len(source.queries) for source in sources if source.enabled)
    if searches > MAX_SEARCHES_PER_RUN:
        raise ValueError(f"{searches} Tavily queries configured; the limit is {MAX_SEARCHES_PER_RUN} per run.")
    return sources


def source_caps(sources: list[SourceConfig]) -> dict[str, SourceCaps]:
    return {
        source.id: SourceCaps(max_items=source.max_items, max_selected=source.max_selected)
        for source in sources
    }


def collect_sources(
    sources: list[SourceConfig],
    *,
    rsshub_image: str = DEFAULT_RSSHUB_IMAGE,
    rsshub_port: int = DEFAULT_RSSHUB_PORT,
    stats: dict[str, SourceStat] | None = None,
) -> list[NormalizedItem]:
    """Collect every enabled source; a failing source is reported and skipped.

    When stats is given, it is filled with one SourceStat per enabled source.
    """
    enabled = [source for source in sources if source.enabled]
    tavily_api_key = os.getenv(TAVILY_API_KEY_ENV, "")
    if not tavily_api_key:
        for source in enabled:
            if source.type == "tavily":
                print(f"Source '{source.id}' skipped: {TAVILY_API_KEY_ENV} is not set.")
        enabled = [source for source in enabled if source.type != "tavily"]
    stats = stats if stats is not None else {}
    for source in enabled:
        stats[source.id] = SourceStat(id=source.id, name=source.name)
    items: list[NormalizedItem] = []

    def run(source: SourceConfig, collect: Callable[[], list[NormalizedItem]]) -> None:
        started = time.monotonic()
        try:
            collected = collect()
            items.extend(collected)
            stats[source.id].fetched = len(collected)
        except Exception as exc:
            stats[source.id].error = _report_source_error(source, exc)
        stats[source.id].duration_s = round(time.monotonic() - started, 2)

    for source in enabled:
        if source.type == "rsshub":
            continue
        run(source, lambda source=source: _collect_source(source, stats, tavily_api_key))

    rsshub_sources = [source for source in enabled if source.type == "rsshub"]
    if rsshub_sources:
        try:
            with temporary_rsshub(image=rsshub_image, port=rsshub_port) as base_url:
                for source in rsshub_sources:
                    run(source, lambda source=source: _collect_rsshub_source(source, base_url))
        except Exception as exc:
            for source in rsshub_sources:
                stats[source.id].error = _report_source_error(source, exc)

    return items


def _collect_source(
    source: SourceConfig, stats: dict[str, SourceStat], tavily_api_key: str
) -> list[NormalizedItem]:
    if source.type == "agentmail":
        response = fetch_messages(limit=source.max_items)
        response = filter_agentmail_response(response, source.exclude_subject_prefixes)
        return normalize_records(response, source_id=source.id, source_type=source.type)

    if source.type == "rss":
        records = [
            item.to_dict()
            for item in fetch_rss_items(source.url, limit=source.max_items, timeout=source.timeout)
        ]
    elif source.type == "tavily":
        records, warning = fetch_tavily_records(source.queries, api_key=tavily_api_key, timeout=source.timeout)
        stats[source.id].error = warning
        return [
            replace(item, source_name=_url_host(item.url) or source.name)
            for item in normalize_records(records, source_id=source.id, source_type=source.type)
        ]
    else:
        raise RuntimeError(f"Unsupported source type '{source.type}'.")
    return _normalized_feed(records, source)


def _collect_rsshub_source(source: SourceConfig, base_url: str) -> list[NormalizedItem]:
    url = rsshub_route_url(source.url, base_url=base_url)
    records = [
        item.to_dict()
        for item in fetch_rss_items(url, limit=source.max_items, timeout=source.timeout)
    ]
    return _normalized_feed(records, source)


def _normalized_feed(records: list[dict], source: SourceConfig) -> list[NormalizedItem]:
    """Show the configured source name, not the feed's own channel title (e.g. 'AI')."""
    items = normalize_records(records, source_id=source.id, source_type=source.type)
    return [replace(item, source_name=source.name) for item in items]


def _url_host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def _report_source_error(source: SourceConfig, error: Exception) -> str:
    message = truncate(str(error))
    print(f"Source '{source.id}' failed: {message}", file=sys.stderr)
    return message


def filter_agentmail_response(
    response: dict[str, object],
    excluded_subject_prefixes: tuple[str, ...],
) -> dict[str, object]:
    messages = response.get("messages", [])
    if not isinstance(messages, list):
        return response

    filtered = [
        message
        for message in messages
        if isinstance(message, dict)
        and not _subject_has_prefix(message.get("subject"), excluded_subject_prefixes)
    ]
    return {**response, "messages": filtered, "count": len(filtered)}


def _subject_has_prefix(subject: object, prefixes: tuple[str, ...]) -> bool:
    normalized = str(subject or "").strip().lower()
    return any(normalized.startswith(prefix) for prefix in prefixes)
