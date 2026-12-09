import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jisiguangyi.delivery import Delivery
from jisiguangyi.store import Store


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.events.append((self.path, self.headers["Webhook-Id"], json.loads(body)))
        if self.path == "/flaky" and len(self.server.events) == 1:
            self.close_connection = True
            return
        if self.path == "/redirect":
            self.send_response(307)
            self.send_header("Location", "/other")
        else:
            self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        pass


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "test.sqlite3")
        server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        server.events = []
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.server = server
        self.base = f"http://127.0.0.1:{server.server_port}"

    def send(self, path):
        endpoint = self.base + path
        request_id = self.store.submit(
            "agent", "submit_feedback", path, {"summary": "Test"}, endpoint,
        )["request_id"]

        def test_headers(event_id, _, body):
            self.assertEqual(json.loads(body)["id"], event_id)
            return {"Webhook-Id": event_id}

        delivery = Delivery(self.store, endpoint, test_headers, max_retries=0, allow_loopback_http=True)
        self.assertTrue(delivery.deliver_once())
        return self.store.get("agent", request_id)

    def test_local_delivery(self):
        status = self.send("/receive")
        self.assertEqual(status["delivery"], "delivered")
        self.assertEqual(self.server.events[0][1], status["request_id"])
        self.assertEqual(self.server.events[0][2]["data"], {"summary": "Test"})

    def test_redirect_is_rejected(self):
        status = self.send("/redirect")
        self.assertEqual(status["delivery"], "failed")
        self.assertEqual([event[0] for event in self.server.events], ["/redirect"])

    def test_plain_http_disabled_by_default(self):
        with self.assertRaises(ValueError):
            Delivery(self.store, self.base, lambda *_: {})

    def test_connection_drop_then_restart(self):
        from unittest.mock import patch

        endpoint = self.base + "/flaky"
        request_id = self.store.submit(
            "agent", "submit_feedback", "flaky", {"summary": "Test"}, endpoint,
        )["request_id"]

        def headers(event_id, *_):
            return {"Webhook-Id": event_id}

        worker = Delivery(self.store, endpoint, headers, max_retries=1, allow_loopback_http=True)
        with patch("jisiguangyi.delivery.time.time", return_value=100):
            self.assertTrue(worker.deliver_once())
        self.assertEqual(self.store.get("agent", request_id)["delivery"], "pending")
        restarted = Store(self.store.path)
        worker = Delivery(restarted, endpoint, headers, max_retries=1, allow_loopback_http=True)
        with patch("jisiguangyi.delivery.time.time", return_value=103):
            self.assertTrue(worker.deliver_once())
        self.assertEqual(restarted.get("agent", request_id)["delivery"], "delivered")
        self.assertEqual([event[1] for event in self.server.events], [request_id, request_id])
