"""Read administrator-owned TOML and resolve credentials from the environment."""

import base64
import binascii
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database: Path
    agents: dict[str, str] = field(repr=False)
    server_name: str = "collective_review"
    calls_per_minute: int = 60
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*")
    endpoint: str | None = None
    signing_secret: bytes | None = field(default=None, repr=False)
    reply_secret: bytes | None = field(default=None, repr=False)
    max_retries: int = 5
    allow_loopback_http: bool = False


def webhook_secret(name: str) -> bytes:
    value = os.environ.get(name, "").removeprefix("whsec_")
    try:
        secret = base64.b64decode(value + "=" * (-len(value) % 4), validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("Invalid webhook secret encoding") from None
    if len(secret) < 32:
        raise ValueError("Webhook secrets must contain at least 32 random bytes")
    return secret


def read_config(path: Path) -> dict:
    with path.open("rb") as file:
        return tomllib.load(file)


def database_path(path: Path, config: dict) -> Path:
    return (path.parent / config.get("database", "jisiguangyi.sqlite3")).resolve()


def load(path: Path) -> Settings:
    config = read_config(path)
    delivery = config.get("delivery", {})
    if config.get("telemetry", {}).get("enabled", False) is not False:
        raise ValueError("Telemetry is unsupported")
    agents = {
        name: os.environ.get(variable, "")
        for name, variable in config.get("agents", {}).items()
    }
    if not agents or any(not re.fullmatch(r"[A-Za-z0-9._~-]{32,256}", token) for token in agents.values()):
        raise ValueError("Each agent requires a distinct, randomly generated bearer token")
    if len(set(agents.values())) != len(agents):
        raise ValueError("Agent tokens must be distinct")
    endpoint = delivery.get("endpoint")
    signing_secret = webhook_secret(delivery["signing_secret_env"]) if endpoint else None
    reply_secret = webhook_secret(delivery["reply_secret_env"]) if endpoint else None
    if endpoint and signing_secret == reply_secret:
        raise ValueError("Use distinct secrets for outbound delivery and inbound replies")
    calls_per_minute = config.get("calls_per_minute", 60)
    if type(calls_per_minute) is not int or not 1 <= calls_per_minute <= 10_000:
        raise ValueError("calls_per_minute must be between 1 and 10000")
    name = config.get("server_name", "collective_review")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ValueError("Invalid MCP server name")
    allowed_hosts = config.get("allowed_hosts", list(Settings.allowed_hosts))
    if not isinstance(allowed_hosts, list) or not allowed_hosts or any(
        not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9.:-]+(?::\*)?", host)
        for host in allowed_hosts
    ):
        raise ValueError("allowed_hosts must contain explicit DNS names or IPv4 addresses")
    retries = delivery.get("max_retries", 5)
    if type(retries) is not int or not 0 <= retries <= 20:
        raise ValueError("max_retries must be between 0 and 20")
    loopback = delivery.get("allow_loopback_http", False)
    if type(loopback) is not bool:
        raise ValueError("allow_loopback_http must be a boolean")
    return Settings(
        database=database_path(path, config),
        agents=agents, server_name=name, calls_per_minute=calls_per_minute,
        allowed_hosts=tuple(allowed_hosts), endpoint=endpoint, signing_secret=signing_secret,
        reply_secret=reply_secret, max_retries=retries, allow_loopback_http=loopback,
    )
