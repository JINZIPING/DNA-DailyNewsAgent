import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from dailynews.core.pipeline import SourceCaps, apply_max_items, prepare_items
from dailynews.ingest.collector import load_sources, source_caps

from helpers import make_item


def selected_counts(ranked) -> Counter:
    return Counter(item.item.source_id for item in ranked)


class MaxSelectedTest(unittest.TestCase):
    def test_max_selected_caps_a_dominant_source(self) -> None:
        # openai-news has the highest source weight, so without a cap it takes max_per_source slots.
        items = [make_item("openai-news", i) for i in range(6)] + [make_item("other", i) for i in range(6)]

        ranked = prepare_items(
            items,
            since_hours=24,
            limit=10,
            max_per_source=5,
            caps={"openai-news": SourceCaps(max_selected=2), "other": SourceCaps(max_selected=5)},
        )

        self.assertEqual(selected_counts(ranked), Counter({"openai-news": 2, "other": 5}))

    def test_default_max_selected_is_two(self) -> None:
        items = [make_item(source, i) for source in ("a", "b", "c") for i in range(5)]

        ranked = prepare_items(items, since_hours=24, limit=10, max_per_source=3)

        self.assertEqual(selected_counts(ranked), Counter({"a": 2, "b": 2, "c": 2}))

    def test_max_per_source_still_applies_when_lower(self) -> None:
        items = [make_item("a", i) for i in range(5)] + [make_item("b", i) for i in range(5)]

        ranked = prepare_items(
            items, since_hours=24, limit=10, max_per_source=1, caps={"a": SourceCaps(max_selected=4)}
        )

        self.assertEqual(selected_counts(ranked), Counter({"a": 1, "b": 1}))


class MaxItemsTest(unittest.TestCase):
    def test_keeps_newest_items_per_source(self) -> None:
        items = [make_item("a", i, hours_ago=i) for i in range(5)] + [make_item("b", i) for i in range(3)]

        kept = apply_max_items(items, {"a": SourceCaps(max_items=2)})

        self.assertEqual(sorted(item.id for item in kept if item.source_id == "a"), ["a-0", "a-1"])
        self.assertEqual(len([item for item in kept if item.source_id == "b"]), 3)

    def test_max_items_limits_candidates_in_prepare(self) -> None:
        # Only the newest item of "a" may compete, even though older ones exist in the window.
        items = [make_item("a", i, hours_ago=i + 1) for i in range(4)] + [make_item("b", i) for i in range(4)]

        ranked = prepare_items(
            items,
            since_hours=24,
            limit=10,
            caps={"a": SourceCaps(max_items=1, max_selected=3), "b": SourceCaps(max_selected=3)},
        )

        self.assertEqual([item.item.id for item in ranked if item.item.source_id == "a"], ["a-0"])


class SourceConfigTest(unittest.TestCase):
    def test_loads_caps_with_defaults_and_legacy_limit(self) -> None:
        config = {
            "sources": [
                {"id": "openai-news", "type": "rss", "name": "OpenAI", "max_items": 20, "max_selected": 2},
                {"id": "legacy", "type": "rss", "name": "Legacy", "limit": 7},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            path.write_text(json.dumps(config))
            caps = source_caps(load_sources(str(path)))

        self.assertEqual(caps["openai-news"], SourceCaps(max_items=20, max_selected=2))
        self.assertEqual(caps["legacy"], SourceCaps(max_items=7, max_selected=2))

    def test_repo_config_caps_openai_at_one_and_ai_era_at_two(self) -> None:
        root = Path(__file__).resolve().parents[1]
        sources = {s.id: s for s in load_sources(str(root / "config" / "sources.json"))}

        self.assertEqual(sources["openai-news"].max_selected, 1)
        self.assertEqual(sources["ai-era-baai"].max_selected, 2)


if __name__ == "__main__":
    unittest.main()
