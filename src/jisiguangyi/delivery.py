"""Send queued events to a single administrator-selected endpoint."""

import json
import time
from collections.abc import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .store import Store, encode


class RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Delivery:
    def __init__(self, store: Store, endpoint: str,
                 sign: Callable[[str, int, bytes], Mapping[str, str]],
                 max_retries: int = 5, *, allow_loopback_http: bool = False):
        url = urlsplit(endpoint)
        if (
            not endpoint.isascii() or not url.hostname
            or url.username is not None or url.password is not None
            or url.fragment or any(char.isspace() or ord(char) < 32 for char in endpoint)
            or "\\" in endpoint
            or (url.scheme != "https" and not (
                allow_loopback_http and url.scheme == "http" and url.hostname in {"127.0.0.1", "::1"}
            ))
        ):
            raise ValueError("Invalid webhook endpoint")
        if url.port == 0 or not 0 <= max_retries <= 20:
            raise ValueError("Invalid webhook port or retry limit")
        self.store = store
        self.endpoint = endpoint
        self.sign = sign
        self.max_attempts = max_retries + 1
        self.opener = build_opener(ProxyHandler({}), RejectRedirects())

    def deliver_once(self) -> bool:
        event = self.store.claim(self.endpoint, time.time(), self.max_attempts, lease_seconds=60)
        if event is None:
            return False
        body = encode({
            "id": event["id"],
            "type": event["kind"],
            "data": json.loads(event["payload"]),
        }).encode("utf-8")
        headers = {
            **self.sign(event["id"], int(time.time()), body),
            "Content-Type": "application/json",
        }
        request = Request(self.endpoint, data=body, headers=headers, method="POST")
        try:
            with self.opener.open(request, timeout=5) as response:
                delivered = 200 <= response.status < 300
        except HTTPError as error:
            error.close()
            delivered = False
        except (URLError, OSError):
            delivered = False
        self.store.finish(
            event["id"], event["lease"], delivered, self.max_attempts,
            retry_at=time.time() + min(300, 2 ** event["attempts"]),
        )
        return True
