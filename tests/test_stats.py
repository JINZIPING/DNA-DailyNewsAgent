import io
import unittest
from unittest import mock

from dailynews.core.pipeline import prepare_items
from dailynews.core.stats import SourceStat, alerts, fill_counts, format_summary, update_health
from dailynews.ingest import collector
from dailynews.ingest.collector import SourceConfig, collect_sources
from dailynews.publish.email_renderer import render_email
from dailynews.summarize.brief import DailyBrief

from helpers import make_item


def stats_for(**fetched: int) -> dict[str, SourceStat]:
    return {sid: SourceStat(id=sid, name=sid.upper(), fetched=n) for sid, n in fetched.items()}


class CollectStatsTest(unittest.TestCase):
    def test_failing_source_is_isolated_and_recorded(self) -> None:
        sources = [
            SourceConfig(id="good", type="rss", name="Good", url="https://good"),
            SourceConfig(id="bad", type="rss", name="Bad", url="https://bad"),
            SourceConfig(id="off", type="rss", name="Off", url="https://off", enabled=False),
        ]

        def fake_collect(source, *args):
            if source.id == "bad":
                raise RuntimeError("boom " + "<p>" * 500)
            return [make_item(source.id, i) for i in range(3)]

        stats: dict[str, SourceStat] = {}
        with mock.patch.object(collector, "_collect_source", side_effect=fake_collect), mock.patch(
            "sys.stderr", new_callable=io.StringIO
        ):
            items = collect_sources(sources, stats=stats)

        self.assertEqual(len(items), 3)
        self.assertEqual(set(stats), {"good", "bad"})
        self.assertEqual(stats["good"].fetched, 3)
        self.assertEqual(stats["bad"].fetched, 0)
        self.assertTrue(stats["bad"].error.startswith("boom"))
        self.assertLess(len(stats["bad"].error), 400)

    def test_fill_counts_after_dedupe_and_selected(self) -> None:
        a = [make_item("a", i) for i in range(4)]
        duplicate = make_item("a", 0)
        b = [make_item("b", i) for i in range(2)]
        items = a + [duplicate] + b
        ranked = prepare_items(items, since_hours=24, limit=10)
        stats = stats_for(a=5, b=2)

        fill_counts(stats, items, ranked)

        self.assertEqual((stats["a"].after_dedupe, stats["a"].selected), (4, 2))
        self.assertEqual((stats["b"].after_dedupe, stats["b"].selected), (2, 2))


class SourceNameTest(unittest.TestCase):
    FEED = """<rss version="2.0"><channel><title>AI</title>
      <item><title>Story</title><link>https://example.com/s</link>
      <pubDate>Wed, 09 Dec 2026 18:00:00 GMT</pubDate></item></channel></rss>"""

    def test_items_use_configured_source_name_not_feed_title(self) -> None:
        sources = [SourceConfig(id="google-ai-blog", type="rss", name="Google AI Blog", url="https://x/feed")]

        with mock.patch("dailynews.ingest.rss._fetch_text", return_value=self.FEED):
            items = collect_sources(sources)

        self.assertEqual([item.source_name for item in items], ["Google AI Blog"])


class HealthStateTest(unittest.TestCase):
    def test_zero_streak_counts_consecutive_days(self) -> None:
        state: dict = {}
        for day, fetched in [("2026-12-01", 5), ("2026-12-02", 0), ("2026-12-03", 0), ("2026-12-04", 0)]:
            stats = stats_for(src=fetched)
            state = update_health(stats, state, today=day)

        self.assertEqual(stats["src"].zero_streak_days, 3)
        self.assertEqual(alerts(stats, alert_after_days=3), ["SRC (src) returned 0 items for 3 consecutive days"])
        self.assertEqual(alerts(stats, alert_after_days=4), [])

    def test_same_day_rerun_does_not_double_count_and_recovers(self) -> None:
        state = update_health(stats_for(src=0), {}, today="2026-12-01")
        state = update_health(stats_for(src=0), state, today="2026-12-01")
        stats = stats_for(src=0)
        update_health(stats, state, today="2026-12-01")
        self.assertEqual(stats["src"].zero_streak_days, 1)

        stats = stats_for(src=4)
        update_health(stats, state, today="2026-12-01")
        self.assertEqual(stats["src"].zero_streak_days, 0)

    def test_summary_and_email_footer_show_alerts(self) -> None:
        stats = stats_for(src=0)
        stats["src"].zero_streak_days = 3

        summary = format_summary(stats, alert_after_days=3)
        html = render_email(
            DailyBrief(headline="h", executive_summary="s", stories=[], generated_at="2026-12-10T00:00:00+00:00"),
            source_alerts=alerts(stats, alert_after_days=3),
        )

        self.assertIn("[!WARNING]", summary)
        self.assertIn("| src | 0 |", summary)
        self.assertIn("Source alert: SRC (src) returned 0 items for 3 consecutive days.", html)


if __name__ == "__main__":
    unittest.main()
