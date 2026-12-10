import io
import json
import unittest
from unittest import mock

from dailynews.llm import openrouter
from dailynews.llm.openrouter import OpenRouterClient
from dailynews.summarize.brief import FALLBACK_HEADLINE, summarize_with_fallback

from helpers import make_item


RECORDS = [make_item("a", i).to_dict() for i in range(3)]


class FakeClient:
    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        if self.error:
            raise self.error
        return self.response


class SummarizeFallbackTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch("sys.stderr", new_callable=io.StringIO)
        self.stderr = patcher.start()
        self.addCleanup(patcher.stop)

    def test_uses_llm_summary_when_available(self) -> None:
        response = {
            "headline": "LLM headline",
            "executive_summary": "LLM summary",
            "stories": [{"id": r["id"], "summary": "s", "why_it_matters": "w"} for r in RECORDS],
        }

        brief = summarize_with_fallback(RECORDS, lambda: FakeClient(response), max_items=3)

        self.assertEqual(brief.headline, "LLM headline")
        self.assertEqual([s.why_it_matters for s in brief.stories], ["w", "w", "w"])

    def test_falls_back_to_headline_list_when_openrouter_fails(self) -> None:
        brief = summarize_with_fallback(
            RECORDS, lambda: FakeClient(error=RuntimeError("OpenRouter request failed: HTTP 503")), max_items=3
        )

        self.assertEqual(brief.headline, FALLBACK_HEADLINE)
        self.assertEqual([s.id for s in brief.stories], [r["id"] for r in RECORDS])
        self.assertEqual([s.title for s in brief.stories], [r["title"] for r in RECORDS])
        self.assertTrue(all(s.source_url for s in brief.stories))
        self.assertIn("HTTP 503", self.stderr.getvalue())

    def test_falls_back_when_client_cannot_be_created(self) -> None:
        def missing_key():
            raise RuntimeError("Environment variable 'OPENROUTER_API_KEY' is required.")

        brief = summarize_with_fallback(RECORDS, missing_key, max_items=2)

        self.assertEqual(len(brief.stories), 2)

    def test_no_records_still_raises(self) -> None:
        with self.assertRaises(RuntimeError):
            summarize_with_fallback([], lambda: FakeClient(error=RuntimeError("x")))


class OpenRouterResponseTest(unittest.TestCase):
    def reply(self, content, finish_reason="stop"):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"choices": [{"finish_reason": finish_reason, "message": {"content": content}}]}
        ).encode()
        return response

    def client(self):
        return OpenRouterClient(api_key="k", model="anthropic/claude-sonnet-5.5")

    def test_parses_json_inside_fences_and_prose(self) -> None:
        content = 'Here is the brief:\n```json\n{"headline": "h", "stories": []}\n```\nDone.'
        with mock.patch.object(openrouter.request, "urlopen", return_value=self.reply(content)):
            self.assertEqual(self.client().generate_json("s", "u"), {"headline": "h", "stories": []})

    def test_truncated_reply_is_an_error_even_if_the_json_parses(self) -> None:
        with mock.patch.object(openrouter.request, "urlopen", return_value=self.reply('{"stories": []}', "length")):
            with self.assertRaisesRegex(RuntimeError, "max_tokens"):
                self.client().generate_json("s", "u")

    def test_malformed_usage_does_not_break_summarize(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {
                "choices": [{"finish_reason": "stop", "message": {"content": '{"headline": "h"}'}}],
                "usage": {"prompt_tokens": 1, "completion_tokens_details": "n/a"},
            }
        ).encode()
        with mock.patch.object(openrouter.request, "urlopen", return_value=response), mock.patch(
            "builtins.print"
        ):
            self.assertEqual(self.client().generate_json("s", "u"), {"headline": "h"})


if __name__ == "__main__":
    unittest.main()
