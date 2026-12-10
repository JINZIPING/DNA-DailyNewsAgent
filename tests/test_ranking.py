import unittest
from dataclasses import replace
from pathlib import Path

from dailynews.ingest.collector import load_sources
from dailynews.rank.dedupe import dedupe_items, normalize_url
from dailynews.rank.scoring import SOURCE_WEIGHTS, HotWord, score_item

from helpers import make_item

ROOT = Path(__file__).resolve().parents[1]


class HotWordMatchTest(unittest.TestCase):
    def score_reasons(self, title: str, term: str) -> list[str]:
        return score_item(make_item("s", 0, title=title), hot_words=[HotWord(term, 5)]).reasons

    def test_matches_chinese_terms_and_english_inside_chinese_text(self) -> None:
        self.assertIn("hot words 大模型 +5", self.score_reasons("Meta发布新大模型", "大模型"))
        self.assertIn("hot words openai +5", self.score_reasons("OpenAI发布GPT新版本", "openai"))

    def test_english_terms_keep_word_boundaries(self) -> None:
        self.assertIn("hot words claude code +5", self.score_reasons("Claude  Code ships hooks", "claude code"))
        self.assertFalse(any("hot words" in r for r in self.score_reasons("Daily mail", "ai")))
        self.assertFalse(any("hot words" in r for r in self.score_reasons("Gemini-based tools", "gem")))

    def test_hyphen_space_and_plural_forms_match(self) -> None:
        self.assertIn("hot words tool use +5", self.score_reasons("Tool-use evals for agents", "tool use"))
        self.assertIn("hot words multi-agent +5", self.score_reasons("Multi agent systems", "multi-agent"))
        self.assertIn("hot words sandbox +5", self.score_reasons("Running code in sandboxes", "sandbox"))
        self.assertIn("hot words agent harness +5", self.score_reasons("Unhobbling agent harnesses", "agent harness"))

    def test_bare_word_does_not_match_inside_a_longer_word(self) -> None:
        self.assertFalse(any("hot words" in r for r in self.score_reasons("A sandboxed runtime", "sandbox")))


class SourceConfigTest(unittest.TestCase):
    def test_sources_follow_the_review(self) -> None:
        sources = {s.id: s for s in load_sources(str(ROOT / "config" / "sources.json"))}

        self.assertNotIn("sebastian-raschka", sources)
        for source_id in (
            "ai-weekly",
            "google-deepmind",
            "google-ai-blog",
            "anthropic-news-mirror",
            "mcp-blog",
            "codex-changelog",
            "cursor-changelog",
            "langchain-blog",
            "simon-willison",
        ):
            self.assertTrue(sources[source_id].enabled, source_id)
        self.assertFalse(sources["claude-code-releases"].enabled)
        self.assertLessEqual(sources["langchain-blog"].max_items, 5)
        self.assertEqual(sources["openai-news"].max_selected, 1)

    def test_source_weights_only_name_configured_sources(self) -> None:
        configured = {s.id for s in load_sources(str(ROOT / "config" / "sources.json"))}

        self.assertEqual(set(SOURCE_WEIGHTS) - configured, set())


if __name__ == "__main__":
    unittest.main()


class DedupeTest(unittest.TestCase):
    def test_changelog_anchors_are_distinct_but_tracking_params_are_not(self) -> None:
        base = "https://developers.openai.com/codex/changelog/"
        items = [
            replace(make_item("codex", 1), url=base + "#github-release-1"),
            replace(make_item("codex", 2), url=base + "#github-release-2"),
            replace(make_item("codex", 3), url=base + "?utm_source=x#github-release-2"),
        ]

        self.assertEqual(len(dedupe_items(items)), 2)
        self.assertEqual(normalize_url("https://A.com/x/?utm_source=y"), "https://a.com/x")


class AnthropicMirrorsTest(unittest.TestCase):
    def test_research_mirror_is_disabled_fallback(self) -> None:
        sources = {s.id: s for s in load_sources(str(ROOT / "config" / "sources.json"))}

        self.assertFalse(sources["anthropic-research-mirror"].enabled)
        self.assertTrue(sources["anthropic-research-rsshub"].enabled)
