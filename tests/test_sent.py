import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from dailynews import cli
from dailynews.core.pipeline import prepare_items_with_window
from dailynews.core.sent import HISTORY_DAYS, exclude_sent, load_sent, record_sent

from helpers import make_item

TODAY = date(2026, 12, 10)


class SentHistoryTest(unittest.TestCase):
    def test_load_drops_entries_older_than_14_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sent.json"
            path.write_text(
                json.dumps(
                    {
                        "https://a.com/new": (TODAY - timedelta(days=HISTORY_DAYS - 1)).isoformat(),
                        "https://a.com/old": (TODAY - timedelta(days=HISTORY_DAYS)).isoformat(),
                    }
                )
            )
            self.assertEqual(set(load_sent(str(path), today=TODAY)), {"https://a.com/new"})

    def test_missing_or_corrupt_file_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{nope")
            self.assertEqual(load_sent(str(Path(tmp) / "none.json"), today=TODAY), {})
            self.assertEqual(load_sent(str(bad), today=TODAY), {})

    def test_record_normalizes_urls_and_keeps_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "state" / "sent.json")
            record_sent(path, ["https://a.com/x/?utm_source=t"], today=TODAY - timedelta(days=1))
            record_sent(path, ["https://b.com/y", ""], today=TODAY)

            self.assertEqual(
                json.loads(Path(path).read_text()),
                {"https://a.com/x": "2026-12-09", "https://b.com/y": "2026-12-10"},
            )


class ExcludeSentTest(unittest.TestCase):
    def test_sent_urls_are_excluded_in_every_window(self) -> None:
        # 3 fresh items, 5 older ones (50h old, so only the 72h window sees them). Sent ones must vanish even after widening.
        fresh = [make_item(s, 0, hours_ago=2) for s in "abc"]
        older = [make_item(s, 1, hours_ago=50) for s in "abcde"]
        items = fresh + older
        sent = {item.url for item in (fresh[0], older[0], older[4])}

        ranked, window = prepare_items_with_window(
            items, since_hours=24, fallback_hours=120, min_items=5, min_sources=2, limit=9,
            caps=None, sent_urls=sent,
        )

        ids = {r.item.id for r in ranked}
        self.assertEqual(window, 72)
        self.assertFalse(ids & {"a-0", "a-1", "e-1"})
        self.assertEqual(len(ids), 5)

    def test_url_match_ignores_tracking_params_but_not_other_urls(self) -> None:
        item = make_item("a", 0)
        same = [item]
        self.assertEqual(exclude_sent(same, {item.url}), [])
        self.assertEqual(exclude_sent(same, {item.url + "-other"}), same)


class RecordSentCommandTest(unittest.TestCase):
    def run_record(self, tmp: str, test_recipient: str) -> Path:
        brief = {
            "headline": "h", "executive_summary": "s", "generated_at": "2026-12-10T00:00:00+00:00",
            "stories": [
                {"id": "1", "title": "t", "summary": "s", "why_it_matters": "", "source_name": "n",
                 "source_url": "https://a.com/1", "published_at": ""}
            ],
        }
        brief_path = Path(tmp) / "brief.json"
        brief_path.write_text(json.dumps(brief))
        state = Path(tmp) / "state" / "sent.json"
        argv = ["dailynews", "record-sent", "--brief", str(brief_path), "--state", str(state)]
        env = {"DAILYNEWS_TEST_RECIPIENT": test_recipient}
        with mock.patch.dict(os.environ, env), mock.patch.object(sys, "argv", argv), mock.patch(
            "sys.stdout", new_callable=io.StringIO
        ):
            cli.main()
        return state

    def test_real_send_records_brief_urls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = self.run_record(tmp, "")
            self.assertEqual(list(json.loads(state.read_text())), ["https://a.com/1"])

    def test_test_send_never_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = self.run_record(tmp, "me@outlook.com")
            self.assertFalse(state.exists())

    def test_test_send_leaves_existing_history_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state" / "sent.json"
            state.parent.mkdir()
            state.write_text('{"https://old.com/x": "2026-12-09"}')
            self.run_record(tmp, "me@outlook.com")
            self.assertEqual(state.read_text(), '{"https://old.com/x": "2026-12-09"}')


if __name__ == "__main__":
    unittest.main()
