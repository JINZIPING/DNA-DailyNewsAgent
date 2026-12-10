from datetime import datetime, timedelta, timezone

from dailynews.core.models import NormalizedItem


def make_item(source_id: str, index: int, *, hours_ago: float = 1, title: str = "") -> NormalizedItem:
    published = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    return NormalizedItem(
        id=f"{source_id}-{index}",
        source_id=source_id,
        source_type="rss",
        source_name=source_id,
        title=title or f"{source_id} story {index}",
        url=f"https://{source_id}.example.com/{index}",
        published_at=published.isoformat(),
        summary="summary",
        content="content",
    )
