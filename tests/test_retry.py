import io
import unittest
from unittest import mock
from urllib import error

from dailynews.core.retry import truncate, with_retries
from dailynews.ingest import rss


def http_error(code: int, body: str = "") -> error.HTTPError:
    return error.HTTPError("https://example.com", code, "err", {}, io.BytesIO(body.encode()))


class WithRetriesTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch("dailynews.core.retry.time.sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)
        stderr = mock.patch("sys.stderr", new_callable=io.StringIO)
        stderr.start()
        self.addCleanup(stderr.stop)

    def test_retries_transient_errors_with_exponential_backoff(self) -> None:
        operation = mock.Mock(side_effect=[TimeoutError(), http_error(503), "ok"])

        self.assertEqual(with_retries(operation, label="t", base_delay=2), "ok")
        self.assertEqual(operation.call_count, 3)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [2, 4])

    def test_gives_up_after_three_retries(self) -> None:
        operation = mock.Mock(side_effect=error.URLError("down"))

        with self.assertRaises(error.URLError):
            with_retries(operation, label="t", base_delay=1)
        self.assertEqual(operation.call_count, 4)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [1, 2, 4])

    def test_does_not_retry_client_errors(self) -> None:
        operation = mock.Mock(side_effect=http_error(404))

        with self.assertRaises(error.HTTPError):
            with_retries(operation, label="t")
        self.assertEqual(operation.call_count, 1)
        self.sleep.assert_not_called()

    def test_rss_fetch_retries_and_truncates_html_error_page(self) -> None:
        page = "<html>" + "x" * 50_000 + "</html>"
        with mock.patch.object(rss.request, "urlopen", side_effect=[http_error(502, page) for _ in range(4)]) as urlopen:
            with self.assertRaises(RuntimeError) as ctx:
                rss.fetch_rss_items("https://example.com/feed")
        self.assertEqual(urlopen.call_count, 4)
        self.assertLess(len(str(ctx.exception)), 400)
        self.assertIn("HTTP 502", str(ctx.exception))


class TruncateTest(unittest.TestCase):
    def test_collapses_whitespace_and_caps_length(self) -> None:
        self.assertEqual(truncate("a \n\n b"), "a b")
        self.assertEqual(truncate("y" * 20, limit=5), "yyyyy... [15 more chars]")


if __name__ == "__main__":
    unittest.main()
