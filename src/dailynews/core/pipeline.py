from __future__ import annotations

from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict
from dataclasses import dataclass

from dailynews.core.models import NormalizedItem, RankedItem
from dailynews.core.sent import exclude_sent
from dailynews.rank.scoring import HotWord, rank_items


DEFAULT_MAX_SELECTED = 2


@dataclass(frozen=True, slots=True)
class SourceCaps:
    max_items: int | None = None
    max_selected: int = DEFAULT_MAX_SELECTED


def filter_recent(
    items: list[NormalizedItem],
    *,
    since_hours: int,
    now: datetime | None = None,
) -> list[NormalizedItem]:
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(hours=since_hours)
    recent: list[NormalizedItem] = []
    for item in items:
        published_at = _parse_datetime(item.published_at or item.fetched_at)
        if published_at and published_at >= cutoff:
            recent.append(item)
    return recent


def prepare_items(
    items: list[NormalizedItem],
    *,
    since_hours: int,
    fallback_hours: int = 72,
    min_items: int = 3,
    min_sources: int = 2,
    limit: int,
    max_per_source: int = 3,
    hot_words: list[HotWord] | None = None,
    caps: dict[str, SourceCaps] | None = None,
    sent_urls: set[str] | None = None,
) -> list[RankedItem]:
    return prepare_items_with_window(
        items,
        since_hours=since_hours,
        fallback_hours=fallback_hours,
        min_items=min_items,
        min_sources=min_sources,
        limit=limit,
        max_per_source=max_per_source,
        hot_words=hot_words,
        caps=caps,
        sent_urls=sent_urls,
    )[0]


def prepare_items_with_window(
    items: list[NormalizedItem],
    *,
    since_hours: int,
    fallback_hours: int = 72,
    min_items: int = 3,
    min_sources: int = 2,
    limit: int,
    max_per_source: int = 3,
    hot_words: list[HotWord] | None = None,
    caps: dict[str, SourceCaps] | None = None,
    sent_urls: set[str] | None = None,
) -> tuple[list[RankedItem], int]:
    """Like prepare_items, also returning the window (hours) that produced the selection.

    URLs already sent are dropped first, so they cannot appear in any window.
    """
    caps = caps or {}
    items = apply_max_items(exclude_sent(items, sent_urls or set()), caps)
    selected: list[RankedItem] = []
    window = since_hours
    for window in widening_windows(since_hours, fallback_hours):
        selected = _rank_and_select(
            filter_recent(items, since_hours=window),
            limit=limit,
            max_per_source=max_per_source,
            min_sources=min_sources,
            hot_words=hot_words,
            caps=caps,
        )
        if _meets_minimums(selected, min_items=min_items, min_sources=min_sources):
            break
    return selected, window


def widening_windows(since_hours: int, fallback_hours: int, step_hours: int = 24) -> list[int]:
    """since_hours, then one more day at a time up to fallback_hours (slow days, weekends)."""
    windows = [since_hours]
    while windows[-1] < fallback_hours:
        windows.append(min(windows[-1] + step_hours, fallback_hours))
    return windows


def apply_max_items(items: list[NormalizedItem], caps: dict[str, SourceCaps]) -> list[NormalizedItem]:
    """Keep at most max_items of the newest items per source before ranking."""
    by_source: dict[str, list[NormalizedItem]] = defaultdict(list)
    for item in items:
        by_source[item.source_id].append(item)
    kept: list[NormalizedItem] = []
    for source_id, source_items in by_source.items():
        max_items = caps.get(source_id, SourceCaps()).max_items
        if max_items is not None:
            source_items = sorted(source_items, key=_item_time, reverse=True)[:max_items]
        kept.extend(source_items)
    return kept


def _item_time(item: NormalizedItem) -> datetime:
    return _parse_datetime(item.published_at or item.fetched_at) or datetime.min.replace(tzinfo=timezone.utc)


def _rank_and_select(
    items: list[NormalizedItem],
    *,
    limit: int,
    max_per_source: int,
    min_sources: int,
    hot_words: list[HotWord] | None,
    caps: dict[str, SourceCaps],
) -> list[RankedItem]:
    ranked = rank_items(items, limit=max(len(items), limit), hot_words=hot_words)

    def source_limit(source_id: str) -> int:
        return min(max_per_source, caps.get(source_id, SourceCaps()).max_selected)

    selected: list[RankedItem] = []
    selected_ids: set[str] = set()
    source_counts: Counter[str] = Counter()

    source_leaders: list[RankedItem] = []
    seen_sources: set[str] = set()
    for ranked_item in ranked:
        source_id = ranked_item.item.source_id
        if source_id not in seen_sources and source_limit(source_id) > 0:
            seen_sources.add(source_id)
            source_leaders.append(ranked_item)
        if len(source_leaders) >= min_sources:
            break

    for ranked_item in source_leaders:
        _add_selected(ranked_item, selected, selected_ids, source_counts)

    for ranked_item in ranked:
        if len(selected) >= limit:
            break
        source_id = ranked_item.item.source_id
        if ranked_item.item.id in selected_ids or source_counts[source_id] >= source_limit(source_id):
            continue
        _add_selected(ranked_item, selected, selected_ids, source_counts)

    return sorted(selected, key=lambda item: item.score, reverse=True)


def _add_selected(
    ranked_item: RankedItem,
    selected: list[RankedItem],
    selected_ids: set[str],
    source_counts: Counter[str],
) -> None:
    selected.append(ranked_item)
    selected_ids.add(ranked_item.item.id)
    source_counts[ranked_item.item.source_id] += 1


def _meets_minimums(
    items: list[RankedItem],
    *,
    min_items: int,
    min_sources: int,
) -> bool:
    source_count = len({item.item.source_id for item in items})
    return len(items) >= min_items and source_count >= min_sources


def _parse_datetime(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
