import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib import error

from dailynews import cli
from dailynews.publish import email
from dailynews.publish.email import parse_recipients, resolve_delivery


class ParseRecipientsTest(unittest.TestCase):
    def test_splits_strips_and_dedupes_case_insensitively(self) -> None:
        self.assertEqual(
            parse_recipients("a@x.com, b@x.com", None, " A@X.com ,,c@x.com", ""),
            ["a@x.com", "b@x.com", "c@x.com"],
        )

    def test_empty_inputs(self) -> None:
        self.assertEqual(parse_recipients(None, "", " , "), [])


class ResolveDeliveryTest(unittest.TestCase):
    def test_normal_send_uses_primary_and_extra(self) -> None:
        recipients, subject = resolve_delivery(
            to="main@x.com", extra="extra@x.com", test_recipient="", subject="DNA Daily Brief"
        )
        self.assertEqual(recipients, ["main@x.com", "extra@x.com"])
        self.assertEqual(subject, "DNA Daily Brief")

    def test_test_recipient_overrides_everyone_and_marks_subject(self) -> None:
        recipients, subject = resolve_delivery(
            to="main@x.com", extra="extra@x.com", test_recipient=" me@outlook.com ", subject="DNA Daily Brief"
        )
        self.assertEqual(recipients, ["me@outlook.com"])
        self.assertEqual(subject, "[TEST] DNA Daily Brief")

    def test_test_recipient_must_be_a_single_address(self) -> None:
        for value in ("a@x.com,b@x.com", "not-an-address"):
            with self.assertRaises(RuntimeError):
                resolve_delivery(to="m@x.com", extra=None, test_recipient=value, subject="s")

    def test_no_recipients_is_an_error(self) -> None:
        with self.assertRaises(RuntimeError):
            resolve_delivery(to="", extra="", test_recipient="", subject="s")


class ResendRetryTest(unittest.TestCase):
    def test_retry_after_503_reuses_the_same_idempotency_key(self) -> None:
        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        requests = []

        def fake_urlopen(req, timeout):
            requests.append(req)
            if len(requests) == 1:
                raise error.HTTPError(req.full_url, 503, "unavailable", {}, io.BytesIO(b"busy"))
            return Response(b'{"id": "email-id"}')

        message = email.EmailMessage(to="me@outlook.com", subject="s", html="<p>x</p>")
        with mock.patch.object(email.request, "urlopen", side_effect=fake_urlopen), mock.patch(
            "dailynews.core.retry.time.sleep"
        ), mock.patch("sys.stderr", new_callable=io.StringIO), mock.patch("sys.stdout", new_callable=io.StringIO):
            result = email.send_email(message, api_key="k")

        self.assertEqual(result, {"id": "email-id"})
        self.assertEqual(len(requests), 2)
        keys = [req.get_header("Idempotency-key") for req in requests]
        self.assertTrue(keys[0])
        self.assertEqual(keys[0], keys[1])


class SendEmailCommandTest(unittest.TestCase):
    def run_send(self, env: dict[str, str]) -> dict:
        brief = {"headline": "h", "executive_summary": "s", "stories": [], "generated_at": "2026-12-10T00:00:00+00:00"}
        captured: dict = {}

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout):
            captured.update(json.loads(req.data))
            return Response(b'{"id": "email-id"}')

        with tempfile.TemporaryDirectory() as tmp:
            brief_path = Path(tmp) / "brief.json"
            html_path = Path(tmp) / "brief.html"
            brief_path.write_text(json.dumps(brief))
            html_path.write_text("<html></html>")
            argv = ["dailynews", "send-email", "--brief", str(brief_path), "--html", str(html_path)]
            with mock.patch.dict(os.environ, {"RESEND_API_KEY": "k", **env}, clear=False), mock.patch.object(
                sys, "argv", argv
            ), mock.patch.object(email.request, "urlopen", side_effect=fake_urlopen), mock.patch(
                "sys.stdout", new_callable=io.StringIO
            ):
                cli.main()
        return captured

    def test_dispatch_test_recipient_ignores_configured_recipients(self) -> None:
        payload = self.run_send(
            {
                "DAILYNEWS_RECIPIENT": "main@x.com",
                "DAILYNEWS_EXTRA_RECIPIENTS": "extra@x.com,other@x.com",
                "DAILYNEWS_TEST_RECIPIENT": "me@outlook.com",
            }
        )
        self.assertEqual(payload["to"], ["me@outlook.com"])
        self.assertTrue(payload["subject"].startswith("[TEST] DNA Daily Brief"))

    def test_scheduled_send_reaches_primary_and_extra(self) -> None:
        payload = self.run_send(
            {
                "DAILYNEWS_RECIPIENT": "main@x.com",
                "DAILYNEWS_EXTRA_RECIPIENTS": "extra@x.com",
                "DAILYNEWS_TEST_RECIPIENT": "",
            }
        )
        self.assertEqual(payload["to"], ["main@x.com", "extra@x.com"])
        self.assertFalse(payload["subject"].startswith("[TEST]"))


if __name__ == "__main__":
    unittest.main()
