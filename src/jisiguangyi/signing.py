"""Standard Webhooks headers shared by delivery and test clients."""

from datetime import datetime, timezone

from standardwebhooks.webhooks import Webhook


def signed_headers(webhook: Webhook, message_id: str, timestamp: int, body: bytes) -> dict[str, str]:
    return {
        "webhook-id": message_id,
        "webhook-timestamp": str(timestamp),
        "webhook-signature": webhook.sign(
            message_id, datetime.fromtimestamp(timestamp, timezone.utc), body,
        ),
    }
