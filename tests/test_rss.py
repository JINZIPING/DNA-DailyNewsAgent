import unittest

from dailynews.ingest.rss import parse_feed


ATOM_FEED = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Simon Willison's Weblog</title>
  <entry>
    <title>Claude Code &amp;amp; MCP notes</title>
    <link href="https://example.com/self" rel="self"/>
    <link href="https://simonwillison.net/2026/Dec/10/notes/" rel="alternate"/>
    <published>2026-12-10T01:02:03+00:00</published>
    <updated>2026-12-10T05:00:00+00:00</updated>
    <summary type="html">&lt;p&gt;Some &lt;b&gt;notes&lt;/b&gt;.&lt;/p&gt;</summary>
    <category term="ai"/>
    <category term="mcp"/>
  </entry>
  <entry>
    <title>v2.1.0</title>
    <link href="https://github.com/anthropics/claude-code/releases/tag/v2.1.0"/>
    <updated>2026-12-09T00:00:00Z</updated>
    <content type="html">&lt;ul&gt;&lt;li&gt;Fix&lt;/li&gt;&lt;/ul&gt;</content>
  </entry>
  <entry>
    <title>No link</title>
  </entry>
</feed>
"""

RSS_FEED = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>OpenAI News</title>
  <item><title>Hello</title><link>https://openai.com/index/hello</link>
  <pubDate>Wed, 09 Dec 2026 18:00:00 GMT</pubDate><description>Hi</description></item>
</channel></rss>
"""


class ParseFeedTest(unittest.TestCase):
    def test_atom_entries_are_parsed(self) -> None:
        items = parse_feed(ATOM_FEED, url="https://simonwillison.net/atom/everything/")

        self.assertEqual(len(items), 2)
        first, second = items
        self.assertEqual(first.title, "Claude Code & MCP notes")
        self.assertEqual(first.url, "https://simonwillison.net/2026/Dec/10/notes/")
        self.assertEqual(first.published_at, "2026-12-10T01:02:03+00:00")
        self.assertEqual(first.summary, "Some notes .")
        self.assertEqual(first.categories, ["ai", "mcp"])
        self.assertEqual(first.source, "Simon Willison's Weblog")
        self.assertEqual(second.url, "https://github.com/anthropics/claude-code/releases/tag/v2.1.0")
        self.assertEqual(second.published_at, "2026-12-09T23:59:59+00:00")
        self.assertEqual(second.summary, "Fix")

    def test_atom_respects_limit(self) -> None:
        self.assertEqual(len(parse_feed(ATOM_FEED, limit=1)), 1)

    def test_rss_still_parsed(self) -> None:
        items = parse_feed(RSS_FEED)

        self.assertEqual([item.title for item in items], ["Hello"])
        self.assertEqual(items[0].published_at, "2026-12-09T18:00:00+00:00")
        self.assertEqual(items[0].source, "OpenAI News")

    def test_date_only_timestamps_mean_the_end_of_that_day(self) -> None:
        rss = (
            '<rss version="2.0"><channel><title>T</title>'
            "<item><title>Midnight</title><link>https://example.com/a</link>"
            "<pubDate>Wed, 09 Dec 2026 00:00:00 +0000</pubDate></item>"
            "<item><title>Timed</title><link>https://example.com/b</link>"
            "<pubDate>Wed, 09 Dec 2026 00:05:00 +0000</pubDate></item>"
            "</channel></rss>"
        )
        atom = (
            '<feed xmlns="http://www.w3.org/2005/Atom"><title>T</title>'
            '<entry><title>Bare date</title><link href="https://example.com/c"/><published>2026-12-09</published></entry>'
            '<entry><title>Timed</title><link href="https://example.com/d"/><published>2026-12-09T00:05:00Z</published></entry>'
            "</feed>"
        )

        self.assertEqual(
            [item.published_at for item in parse_feed(rss)],
            ["2026-12-09T23:59:59+00:00", "2026-12-09T00:05:00+00:00"],
        )
        self.assertEqual(
            [item.published_at for item in parse_feed(atom)],
            ["2026-12-09T23:59:59+00:00", "2026-12-09T00:05:00Z"],
        )


if __name__ == "__main__":
    unittest.main()
