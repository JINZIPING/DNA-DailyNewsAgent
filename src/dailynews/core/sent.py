from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from dailynews.core.models import NormalizedItem
from dailynews.core.stats import load_state, save_state
from dailynews.rank.dedupe import normalize_url


HISTORY_DAYS = 14


def load_sent(path: str | None, *, today: date) -> dict[str, str]:
    """Load {url: date sent}, dropping entries older than HISTORY_DAYS."""
    cutoff = (today - timedelta(days=HISTORY_DAYS)).isoformat()
    payload: dict[str, Any] = load_state(path)
    return {
        str(url): str(day)
        for url, day in payload.items()
        if isinstance(day, str) and day > cutoff
    }


def exclude_sent(items: list[NormalizedItem], sent_urls: set[str]) -> list[NormalizedItem]:
    if not sent_urls:
        return items
    return [item for item in items if not item.url or normalize_url(item.url) not in sent_urls]


def record_sent(path: str, urls: list[str], *, today: date) -> dict[str, str]:
    sent = load_sent(path, today=today)
    for url in urls:
        normalized = normalize_url(url)
        if normalized:
            sent[normalized] = today.isoformat()
    save_state(path, sent)
    return sent
