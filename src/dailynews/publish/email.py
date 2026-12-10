from __future__ import annotations

from dataclasses import dataclass
import json
import os
import uuid
from urllib import error, request

from dailynews.core.retry import http_error_body, with_retries


DEFAULT_FROM_NAME = "DNA Daily Brief"
DEFAULT_FROM_EMAIL = "dna@sharkshark-studio.xyz"
RESEND_EMAILS_URL = "https://api.resend.com/emails"


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    html: str
    from_name: str = DEFAULT_FROM_NAME
    from_email: str = DEFAULT_FROM_EMAIL


def parse_recipients(*values: str | None) -> list[str]:
    """Split comma-separated recipient strings, dropping blanks and duplicates."""
    recipients: list[str] = []
    seen: set[str] = set()
    for value in values:
        for part in (value or "").split(","):
            address = part.strip()
            if address and address.lower() not in seen:
                seen.add(address.lower())
                recipients.append(address)
    return recipients


def resolve_delivery(
    *,
    to: str | None,
    extra: str | None,
    test_recipient: str | None,
    subject: str,
) -> tuple[list[str], str]:
    """Return (recipients, subject) for a send.

    A test recipient replaces every configured recipient, including the extra list,
    and marks the subject with [TEST].
    """
    if (test_recipient or "").strip():
        recipients = parse_recipients(test_recipient)
        if len(recipients) != 1 or "@" not in recipients[0]:
            raise RuntimeError("test_recipient must be exactly one email address.")
        return recipients, f"[TEST] {subject}"
    recipients = parse_recipients(to, extra)
    if not recipients:
        raise RuntimeError("No email recipients configured.")
    return recipients, subject


def send_email(
    message: EmailMessage,
    *,
    api_key: str | None = None,
    api_key_env: str = "RESEND_API_KEY",
) -> dict[str, object]:
    resolved_api_key = api_key or os.getenv(api_key_env)
    if not resolved_api_key:
        raise RuntimeError(f"Environment variable '{api_key_env}' is required.")

    recipients = parse_recipients(message.to)
    payload = {
        "from": f"{message.from_name} <{message.from_email}>",
        "to": recipients,
        "subject": message.subject,
        "html": message.html,
    }
    body = json.dumps(payload).encode("utf-8")
    resend_request = request.Request(
        RESEND_EMAILS_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {resolved_api_key}",
            "Content-Type": "application/json",
            "User-Agent": "DNA-DailyNewsAgent/2",
            # Lets Resend drop a duplicate if a retry follows a request that was actually delivered.
            "Idempotency-Key": str(uuid.uuid4()),
        },
        method="POST",
    )


    def post() -> str:
        with request.urlopen(resend_request, timeout=20) as response:
            return response.read().decode("utf-8")

    try:
        response_body = with_retries(post, label="Resend")
    except error.HTTPError as exc:
        raise RuntimeError(f"Resend email request failed: {http_error_body(exc)}") from exc

    result = json.loads(response_body)
    print(f"Sent daily brief to {len(recipients)} recipient(s)")
    return result
