from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from dailynews.core.models import NormalizedItem, RankedItem
from dailynews.rank.dedupe import dedupe_items


DEFAULT_ALERT_AFTER_DAYS = 3
HISTORY_DAYS = 30


@dataclass(slots=True)
class SourceStat:
    id: str
    name: str
    fetched: int = 0
    after_dedupe: int = 0
    selected: int = 0
    error: str = ""
    duration_s: float = 0.0
    zero_streak_days: int = 0


def fill_counts(
    stats: dict[str, SourceStat],
    items: list[NormalizedItem],
    ranked: list[RankedItem],
) -> None:
    deduped = Counter(item.source_id for item in dedupe_items(items))
    selected = Counter(item.item.source_id for item in ranked)
    for source_id, stat in stats.items():
        stat.after_dedupe = deduped[source_id]
        stat.selected = selected[source_id]


def update_health(stats: dict[str, SourceStat], state: dict[str, Any], *, today: str) -> dict[str, Any]:
    """Record today's fetched count per source and set each source's consecutive zero-item day streak.

    State is keyed by date, so re-running on the same day replaces that day instead of
    counting it twice; the best count of the day wins.
    """
    sources = state.setdefault("sources", {})
    for source_id, stat in stats.items():
        history: dict[str, int] = sources.setdefault(source_id, {})
        history[today] = max(history.get(today, 0), stat.fetched)
        for day in sorted(history)[:-HISTORY_DAYS]:
            del history[day]
        streak = 0
        for day in sorted(history, reverse=True):
            if history[day] > 0:
                break
            streak += 1
        stat.zero_streak_days = streak
    return state


def alerts(stats: dict[str, SourceStat], *, alert_after_days: int) -> list[str]:
    return [
        f"{stat.name} ({stat.id}) returned 0 items for {stat.zero_streak_days} consecutive days"
        for stat in stats.values()
        if alert_after_days > 0 and stat.zero_streak_days >= alert_after_days
    ]


def load_state(path: str | None) -> dict[str, Any]:
    if not path or not Path(path).exists():
        return {}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def save_state(path: str, state: dict[str, Any]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def stats_payload(
    stats: dict[str, SourceStat], *, alert_after_days: int, window_hours: int | None = None
) -> dict[str, Any]:
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_hours": window_hours,
        "alert_after_days": alert_after_days,
        "sources": [asdict(stat) for stat in stats.values()],
        "alerts": alerts(stats, alert_after_days=alert_after_days),
    }


def format_table(stats: dict[str, SourceStat]) -> str:
    lines = [
        "| Source | Fetched | After dedupe | Selected | Zero-day streak | Duration (s) | Error |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for stat in stats.values():
        error = stat.error.replace("|", "\\|")
        lines.append(
            f"| {stat.id} | {stat.fetched} | {stat.after_dedupe} | {stat.selected} | "
            f"{stat.zero_streak_days} | {stat.duration_s:.1f} | {error} |"
        )
    return "\n".join(lines)


def format_summary(
    stats: dict[str, SourceStat], *, alert_after_days: int, window_hours: int | None = None
) -> str:
    parts = ["## Source stats", ""]
    if window_hours is not None:
        parts += [f"Window used: {window_hours}h", ""]
    for line in alerts(stats, alert_after_days=alert_after_days):
        parts.append(f"> [!WARNING]\n> {line}\n")
    parts.append(format_table(stats))
    return "\n".join(parts) + "\n"
