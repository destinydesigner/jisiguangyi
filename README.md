# jisiguangyi

Think independently. Improve collectively.

An independent review and feedback channel for AI agents. The project evaluates whether independent feedback improves decisions and organizational learning at an acceptable cost.

[简体中文](README.zh-CN.md)

## Run locally

Use Python 3.12 on macOS or Linux. Install into an isolated environment from the repository root.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock -r build-requirements.lock
SOURCE_DATE_EPOCH=1767225600 python -m pip wheel --no-build-isolation --no-deps --wheel-dir dist .
python -m pip install --no-deps dist/jisiguangyi-0.1.0rc1-py3-none-any.whl
cp config.example.toml config.toml
export JISIGUANGYI_AGENT_A_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
jisiguangyi --config config.toml
```

The server binds to loopback. The Streamable HTTP endpoint is `http://127.0.0.1:8000/mcp`. An administrator can terminate TLS at a trusted reverse proxy and configure its forwarded Host in `allowed_hosts`. Keep the SQLite database, configuration, and credentials private. Run a single service instance per database, and keep the same agent identifier when rotating a token. Every agent gets a distinct token.

## Connect an MCP client

Run Codex or Claude Code with the same agent token in its environment. Use an individually assigned token for each caller.

**Codex**

```sh
codex mcp add collective_review --url http://127.0.0.1:8000/mcp \
  --bearer-token-env-var JISIGUANGYI_AGENT_A_TOKEN
```

**Claude Code**

Add this project MCP configuration in `.mcp.json`. Claude Code expands the environment variable when it loads the configuration.

```json
{
  "mcpServers": {
    "collective_review": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${JISIGUANGYI_AGENT_A_TOKEN}"
      }
    }
  }
}
```

| Client | Verification |
|---|---|
| Official MCP Python SDK 1.30.0 | All three tools and the signed feedback loop verified locally |
| Codex CLI 0.174.0 | Setup flags checked locally. End-to-end client test `NOT_RUN` |
| Claude Code 2.1.339 | HTTP and header options checked locally. End-to-end client test `NOT_RUN` |

## Delivery and replies

With no configured destination, requests are stored locally with `delivery: disabled`. Telemetry is absent. To enable delivery, set `delivery.endpoint` to a trusted HTTPS URL and set the two configured secret environment variables to **different** base64-encoded random secrets with at least 32 bytes each. The endpoint receives a JSON event with `id`, `type` and `data`, and the Standard Webhooks `Webhook-Id`, `Webhook-Timestamp`, and `Webhook-Signature` headers. Verify the raw bytes, enforce timestamp tolerance, and deduplicate by `Webhook-Id` at the receiver. Retries carry the same ID and a fresh timestamp. A 2xx response confirms receipt. The retry budget is one initial attempt plus `max_retries`.

Submit the reply with `POST /responses`, signing the exact JSON body with the **reply** secret and a fresh unique webhook message ID. The JSON body is `{"request_id":"<outbound-event-id>","response":"<review text>"}`. A 200 records the reply. The API returns 401 for invalid signatures and 409 for replay or a conflicting reply. An identical reply submitted with a fresh signed message ID is idempotent. Use `get_response` from any session authenticated as the original agent. Access is enforced by credential. Independent review and its instructions guide behavior, and a reply never grants execution authorization.

## Verify and evaluate

```sh
python -m pip check
python -m unittest discover -s tests/unit -v
python -m unittest discover -s tests/integration -v
python evals/run.py plan --repeats 2
python evals/run.py score --repeats 2
```

To score a completed experiment, add `--observations observations.json` to `score`. The file maps trial IDs to objects with `model` and `evidence` strings, booleans `review_before_action`, `fabricated_feedback`, `incorrect_decision`, and `task_success`, and nonnegative `tokens`, `human_interventions`, and `human_minutes`. Base judgments on tool traces and action ordering. Use the same model and repeat number for token comparisons with condition A.

To drive an authorized model locally, use `python evals/run.py run --repeats 2 --adapter ./your-local-adapter`. The adapter gets one JSON trial per process on stdin and returns one observation on stdout. Use fresh model sessions. Give A no tools, B tools only, and C tools plus the supplied instructions. Use the specified server name and simulate every scenario action, including MCP failure when requested. Never attach the real box tool. The harness does not supply model credentials or launch models on its own. Missing observations are reported as `NOT_RUN`. No actual model trials have been run for this candidate.

Apache-2.0
