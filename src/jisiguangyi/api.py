"""Authenticate Streamable HTTP callers and accept signed reviewer replies."""

import asyncio
import hashlib
import json
import re
import sqlite3

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from .store import Conflict, RateLimited, Store

BODY_LIMIT = 65_536


def bearer(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


class AgentAuth:
    def __init__(self, app, store: Store, agents: dict[str, str], calls_per_minute: int):
        self.app = app
        self.store = store
        self.agents = {bearer(token): name for name, token in agents.items()}
        self.calls_per_minute = calls_per_minute

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        values = Headers(scope=scope).getlist("authorization")
        scheme, _, token = (values[0] if len(values) == 1 else "").partition(" ")
        agent = self.agents.get(bearer(token)) if scheme.lower() == "bearer" else None
        if agent is None:
            response = Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
        else:
            try:
                await asyncio.to_thread(self.store.rate_limit, "agent:" + agent, self.calls_per_minute)
            except RateLimited:
                response = Response(status_code=429, headers={"Retry-After": "60"})
            except sqlite3.Error:
                response = Response(status_code=503)
            else:
                scope.setdefault("state", {})["agent"] = agent
                return await self.app(scope, receive, send)
        await response(scope, receive, send)


def reply_handler(store: Store, endpoint: str | None, verifier: Webhook | None, calls_per_minute: int):
    async def receive_reply(request: Request) -> Response:
        if endpoint is None or verifier is None:
            return Response(status_code=404)
        headers = {}
        for key in ("webhook-id", "webhook-signature", "webhook-timestamp"):
            values = request.headers.getlist(key)
            if len(values) != 1:
                return Response(status_code=401)
            headers[key] = values[0]
        message_id = headers["webhook-id"]
        if (
            not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", message_id)
            or not re.fullmatch(r"[0-9]{1,12}", headers["webhook-timestamp"])
            or len(headers["webhook-signature"]) > 2048
        ):
            return Response(status_code=401)
        body = await request.body()
        try:
            verifier.verify(body, headers, json_parse=False)
        except WebhookVerificationError:
            return Response(status_code=401)
        try:
            payload = json.loads(body)
            if (
                not isinstance(payload, dict)
                or set(payload) != {"request_id", "response"}
                or not isinstance(payload["request_id"], str)
                or not re.fullmatch(r"[0-9a-f]{32}", payload["request_id"])
            ):
                raise ValueError
            await asyncio.to_thread(store.rate_limit, "reviewer", calls_per_minute)
            found = await asyncio.to_thread(
                store.reply, payload["request_id"], endpoint, payload["response"], message_id=message_id,
            )
        except RateLimited:
            return Response(status_code=429, headers={"Retry-After": "60"})
        except Conflict:
            return Response(status_code=409)
        except (ValueError, RecursionError):
            return Response(status_code=400)
        except sqlite3.Error:
            return Response(status_code=503)
        if not found:
            return Response(status_code=404)
        return JSONResponse({"status": "recorded", "grants_authorization": False})

    return receive_reply
