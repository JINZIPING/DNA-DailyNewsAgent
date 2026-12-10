from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timezone
from email.utils import parsedate_to_datetime
from html import unescape
import re
from typing import Any
from urllib import error, request
import xml.etree.ElementTree as ET

from dailynews.core.retry import http_error_body, with_retries


AI_ERA_RSS_URL = "https://link.baai.ac.cn/@AI_era.rss"


@dataclass(frozen=True, slots=True)
class RssItem:
    title: str
    url: str
    published_at: str
    summary: str
    categories: list[str]
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "url": self.url,
            "published_at": self.published_at,
            "summary": self.summary,
            "categories": self.categories,
            "source": self.source,
        }


ATOM_NS = "{http://www.w3.org/2005/Atom}"


def fetch_rss_items(url: str, *, limit: int = 25, timeout: int = 20) -> list[RssItem]:
    return parse_feed(_fetch_text(url, timeout=timeout), url=url, limit=limit)


def parse_feed(text: str, *, url: str = "", limit: int = 25) -> list[RssItem]:
    root = ET.fromstring(text)
    if root.tag == f"{ATOM_NS}feed":
        return _parse_atom(root, url=url, limit=limit)
    channel = root.find("channel")
    if channel is None:
        return []

    source = _text(channel, "title") or url
    items: list[RssItem] = []
    for item in channel.findall("item"):
        item_url = _text(item, "link") or _text(item, "guid")
        summary = _clean_html(_text(item, "description"))
        title = _text(item, "title") or _derive_title(summary) or item_url
        if not item_url:
            continue
        items.append(
            RssItem(
                title=title,
                url=item_url,
                published_at=_normalize_date(_text(item, "pubDate")),
                summary=summary,
                categories=[category.text.strip() for category in item.findall("category") if category.text],
                source=source,
            )
        )
        if len(items) >= limit:
            break
    return items


def _parse_atom(feed: ET.Element, *, url: str, limit: int) -> list[RssItem]:
    source = _clean_html(_text(feed, f"{ATOM_NS}title")) or url
    items: list[RssItem] = []
    for entry in feed.findall(f"{ATOM_NS}entry"):
        entry_url = _atom_link(entry)
        if not entry_url:
            continue
        summary = _clean_html(_text(entry, f"{ATOM_NS}summary") or _text(entry, f"{ATOM_NS}content"))
        title = _clean_html(_text(entry, f"{ATOM_NS}title")) or _derive_title(summary) or entry_url
        items.append(
            RssItem(
                title=title,
                url=entry_url,
                published_at=_normalize_atom_date(
                    _text(entry, f"{ATOM_NS}published") or _text(entry, f"{ATOM_NS}updated")
                ),
                summary=summary,
                categories=[
                    category.get("term", "").strip()
                    for category in entry.findall(f"{ATOM_NS}category")
                    if category.get("term", "").strip()
                ],
                source=source,
            )
        )
        if len(items) >= limit:
            break
    return items


def _atom_link(entry: ET.Element) -> str:
    links = entry.findall(f"{ATOM_NS}link")
    for link in links:
        if link.get("rel", "alternate") == "alternate" and link.get("href"):
            return link.get("href", "").strip()
    return next((link.get("href", "").strip() for link in links if link.get("href")), "")


def _fetch_text(url: str, *, timeout: int = 20) -> str:
    rss_request = request.Request(url, headers={"User-Agent": "DNA-DailyNewsAgent/2"})

    def fetch() -> str:
        with request.urlopen(rss_request, timeout=timeout) as response:
            return response.read().decode("utf-8")

    try:
        return with_retries(fetch, label=f"RSS {url}")
    except error.HTTPError as exc:
        raise RuntimeError(f"RSS request failed: {http_error_body(exc)}") from exc
    except TimeoutError as exc:
        raise RuntimeError(f"RSS request timed out after {timeout}s: {url}") from exc


def _text(node: ET.Element, tag: str) -> str:
    child = node.find(tag)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _normalize_date(value: str) -> str:
    if not value:
        return ""
    try:
        return _end_of_day_if_midnight(parsedate_to_datetime(value)).isoformat()
    except (TypeError, ValueError, OverflowError):
        return value


def _normalize_atom_date(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    adjusted = _end_of_day_if_midnight(parsed)
    return adjusted.isoformat() if adjusted != parsed else value


def _end_of_day_if_midnight(value: datetime) -> datetime:
    """Feeds that only know the day (a bare date, or a midnight timestamp) mean "sometime that day".

    Read that as the end of the day, so a post dated yesterday is not already 24h+ old when the
    00:17 UTC run starts.
    """
    if value.time() == time(0):
        return value.replace(hour=23, minute=59, second=59)
    return value


def _clean_html(value: str) -> str:
    text = unescape(value)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"(https?://)\s+", r"\1", text)


def _derive_title(summary: str) -> str:
    if not summary:
        return ""
    first_sentence = re.split(r"[。.!?！？]", summary, maxsplit=1)[0].strip()
    return first_sentence[:80]
