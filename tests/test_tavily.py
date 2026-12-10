import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from dailynews.core.stats import SourceStat
from dailynews.rank.dedupe import dedupe_items
from dailynews.ingest import tavily
from dailynews.ingest.collector import SourceConfig, collect_sources, load_sources
from dailynews.ingest.tavily import TavilyQuery

from test_retry import http_error


def tavily_source(*queries: TavilyQuery) -> SourceConfig:
    return SourceConfig(id="tavily-search", type="tavily", name="Tavily Search", queries=queries)


def api_response(results: list[dict], credits: int = 1) -> mock.MagicMock:
    response = mock.MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(
        {"results": results, "usage": {"credits": credits}}
    ).encode()
    return response


class TavilySourceTest(unittest.TestCase):
    def setUp(self) -> None:
        stdout = mock.patch("sys.stdout", new_callable=io.StringIO)
        self.stdout = stdout.start()
        self.addCleanup(stdout.stop)
        stderr = mock.patch("sys.stderr", new_callable=io.StringIO)
        stderr.start()
        self.addCleanup(stderr.stop)

    def test_missing_key_skips_the_source_without_stats_or_requests(self) -> None:
        stats: dict[str, SourceStat] = {}
        with mock.patch.dict("os.environ", {"TAVILY_API_KEY": ""}), mock.patch.object(
            tavily.request, "urlopen"
        ) as urlopen:
            items = collect_sources([tavily_source(TavilyQuery("agent harness", 5))], stats=stats)

        self.assertEqual(items, [])
        self.assertEqual(stats, {})
        urlopen.assert_not_called()
        self.assertEqual(self.stdout.getvalue().count("skipped"), 1)

    def test_results_become_items_labelled_by_host_and_dedupe_with_rss(self) -> None:
        results = [
            {
                "title": "Sandboxes for agents",
                "url": "https://Example.com/post/?utm_source=x",
                "content": "microVM isolation",
                "published_date": "Wed, 09 Dec 2026 18:00:00 GMT",
            },
            {"title": "Undated", "url": "https://example.com/other", "content": "", "published_date": None},
        ]
        stats: dict[str, SourceStat] = {}
        with mock.patch.dict("os.environ", {"TAVILY_API_KEY": "k"}), mock.patch.object(
            tavily.request, "urlopen", return_value=api_response(results, credits=2)
        ) as urlopen:
            items = collect_sources(
                [tavily_source(TavilyQuery("agent sandbox microVM", 5, topic="news"))], stats=stats
            )

        self.assertEqual(items[0].published_at, "2026-12-09T18:00:00+00:00")
        self.assertEqual([item.source_name for item in items], ["example.com", "example.com"])
        rss_copy = replace(items[0], source_id="rss", source_type="rss", url="https://example.com/post/")
        self.assertEqual(len(dedupe_items([*items, rss_copy])), 2)
        self.assertEqual(stats["tavily-search"].fetched, 2)
        body = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(
            (body["query"], body["topic"], body["search_depth"], body["time_range"], body["max_results"]),
            ("agent sandbox microVM", "news", "basic", "day", 5),
        )
        self.assertIn("2 credits used", self.stdout.getvalue())

    def test_one_failing_query_does_not_drop_the_others(self) -> None:
        good = api_response([{"title": "Harness", "url": "https://example.com/h", "content": "c"}])
        with mock.patch.dict("os.environ", {"TAVILY_API_KEY": "k"}), mock.patch.object(
            tavily.request, "urlopen", side_effect=[http_error(432, "plan limit"), good]
        ):
            stats: dict[str, SourceStat] = {}
            items = collect_sources(
                [tavily_source(TavilyQuery("a", 5), TavilyQuery("b", 5))], stats=stats
            )

        self.assertEqual([item.title for item in items], ["Harness"])
        self.assertEqual(stats["tavily-search"].error, "1/2 searches failed: Tavily request failed: HTTP 432 plan limit")

    def test_all_queries_failing_is_recorded_as_a_source_error(self) -> None:
        with mock.patch.dict("os.environ", {"TAVILY_API_KEY": "k"}), mock.patch.object(
            tavily.request, "urlopen", side_effect=http_error(401, "bad key")
        ):
            stats: dict[str, SourceStat] = {}
            items = collect_sources([tavily_source(TavilyQuery("a", 5))], stats=stats)

        self.assertEqual(items, [])
        self.assertIn("401", stats["tavily-search"].error)

    def test_query_budget_is_enforced_when_loading_sources(self) -> None:
        queries = [{"query": f"q{i}", "max_items": 1} for i in range(tavily.MAX_SEARCHES_PER_RUN + 1)]
        config = {"sources": [{"id": "t", "type": "tavily", "name": "T", "queries": queries}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sources.json"
            path.write_text(json.dumps(config))

            with self.assertRaisesRegex(ValueError, "limit is 15"):
                load_sources(str(path))


if __name__ == "__main__":
    unittest.main()
