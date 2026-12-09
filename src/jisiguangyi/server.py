"""Run the independent review service over Streamable HTTP."""

import argparse
import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import RequestBodyLimitMiddleware, TransportSecuritySettings
from standardwebhooks.webhooks import Webhook
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.routing import Mount, Route

from .api import BODY_LIMIT, AgentAuth, reply_handler
from .config import Settings, load
from .delivery import Delivery
from .signing import signed_headers
from .store import Store
from .tools import INSTRUCTIONS, register


def create_app(settings: Settings) -> Starlette:
    store = Store(settings.database)
    mcp = FastMCP(
        settings.server_name, instructions=INSTRUCTIONS, stateless_http=True, json_response=True,
        max_request_body_size=BODY_LIMIT,
        transport_security=TransportSecuritySettings(allowed_hosts=list(settings.allowed_hosts)),
    )
    register(mcp, store, settings.endpoint)
    mcp_app = AgentAuth(mcp.streamable_http_app(), store, settings.agents, settings.calls_per_minute)
    delivery = verifier = None
    if settings.endpoint:
        if not settings.signing_secret or not settings.reply_secret:
            raise ValueError("Delivery requires both webhook secrets")
        delivery = Delivery(
            store, settings.endpoint, partial(signed_headers, Webhook(settings.signing_secret)),
            settings.max_retries, allow_loopback_http=settings.allow_loopback_http,
        )
        verifier = Webhook(settings.reply_secret)
    else:
        store.fail_unconfigured_delivery()

    async def poll(stop: asyncio.Event):
        assert delivery is not None
        while not stop.is_set():
            try:
                if await asyncio.to_thread(delivery.deliver_once):
                    continue
            except sqlite3.Error:
                logging.getLogger(__name__).warning("Delivery storage unavailable")
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.25)
            except TimeoutError:
                pass

    @asynccontextmanager
    async def lifespan(_):
        async with mcp.session_manager.run():
            async with asyncio.TaskGroup() as tasks:
                stop = asyncio.Event()
                if delivery:
                    tasks.create_task(poll(stop))
                try:
                    yield
                finally:
                    stop.set()

    handler = reply_handler(store, settings.endpoint, verifier, settings.calls_per_minute)
    return Starlette(routes=[
        Route("/responses", handler, methods=["POST"]),
        Mount("/", app=mcp_app),
    ], lifespan=lifespan, middleware=[Middleware(RequestBodyLimitMiddleware, max_body_size=BODY_LIMIT)])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        settings = load(args.config)
        app = create_app(settings)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        parser.error("Invalid configuration or database unavailable")
    # SDK diagnostics can contain untrusted validation details.
    logging.getLogger("mcp").addHandler(logging.NullHandler())
    logging.getLogger("mcp").propagate = False
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
