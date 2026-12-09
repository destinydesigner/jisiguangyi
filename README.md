# jisiguangyi

Think independently. Improve collectively.

An independent review and feedback channel for AI agents. The project evaluates whether independent feedback improves decisions and organizational learning at an acceptable cost.

[简体中文](README.zh-CN.md)

## Development Workflow

Run from the repository root on macOS or Linux. An existing `.venv` is reused. Python 3.12 is needed if the virtual environment has to be created.

```sh
./dev init       # once: install locked dependencies and the project in editable mode
./dev register   # once: register the local server in Codex as jisiguangyi-dev
./dev            # start the server in this terminal
```

Open another terminal in the repository and run `./dev codex` to launch Codex with the local credential. The registration persists across server restarts and Codex sessions. Keep Codex's normal approval policy and approve the local tools when prompted.

For Codex Desktop or direct CLI launches on the same VM, replace `bearer_token_env_var` in the existing `[mcp_servers.jisiguangyi-dev]` section of `~/.codex/config.toml` with the helper below. Use the checkout's absolute path, then start a fresh Codex session.

```toml
[mcp_servers.jisiguangyi-dev]
url = "http://127.0.0.1:8000/mcp"
http_headers_helper = "'/absolute/path/to/jisiguangyi/dev' headers"
```

| Task | Command |
|---|---|
| Start | `./dev` |
| Stop | Press Ctrl+C in the server terminal |
| Restart after a source change | Press Ctrl+C, then run `./dev` again |
| Run all tests | `./dev test` |

The server starts on `http://127.0.0.1:8000/mcp`. The editable install loads Python directly from `src/`. After changing source, restart the server to load the changes. Rerun `./dev init` when dependencies or package metadata change.

The ignored `.dev/` directory holds the development configuration, SQLite database, and a persistent agent token. The directory is owner-only and the token file has mode `0600`. The terminal registration stores the token's environment variable name. The desktop setup stores the helper command. Both read the token from the same file. The development configuration starts with delivery disabled.

### Keep the server running in a Dev VM

Use the VM's existing Zellij installation. Stop a foreground server before switching to the detached session.

```sh
./dev up                      # start the dedicated background session
./dev status                  # show the database path and check an authenticated MCP handshake
zellij attach jisiguangyi-dev  # view live server logs
./dev down                    # stop the detached server from a separate terminal
./dev up                      # start again after editing source
```

Detach from Zellij or disconnect from the VM and the session keeps running. After a VM reboot, run `./dev up` again. Both launch modes use the same `.dev/config.toml`. By default the database is `<checkout>/.dev/jisiguangyi.sqlite3`. A relative `database` setting is resolved alongside the configuration file, and `./dev admin path` prints the actual absolute path. Restarting or editing source leaves the database in place.

### Inspect feedback

```sh
./dev admin path
./dev admin list --limit 10
./dev admin show REQUEST_ID
./dev admin stats
```

These commands read the configured SQLite file directly and also work while the server is stopped. Run them as the local database owner. `list` shows the latest requests and their authenticated source, `show` includes the full request and reply, and `stats` reports counts by request type, delivery state, and review state. Keep command output private when it contains real feedback.

Timestamps are UTC. `created_at` marks the first persisted submission, `delivered_at` marks confirmed webhook receipt, and `replied_at` marks the first accepted reply. The server adds the timestamp columns to existing databases on startup. Historical times that were never recorded and stages that have not occurred are shown as `null`.

## Release Workflow

Use a separate Python 3.12 environment to verify an installed wheel.

```sh
python3.12 -m venv .venv/release
. .venv/release/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock -r build-requirements.lock
SOURCE_DATE_EPOCH=1767225600 python -m pip wheel --no-build-isolation --no-deps --wheel-dir dist .
python -m pip install --no-deps dist/jisiguangyi-0.1.0rc1-py3-none-any.whl
python -m pip check
python -m unittest discover -s tests/unit -v
python -m unittest discover -s tests/integration -v
```

For a wheel-based server, copy `config.example.toml` to a private configuration location, set the agent bearer token environment variables named in that file, and run `jisiguangyi --config /path/to/config.toml`. The server binds to loopback. An administrator can terminate TLS at a trusted reverse proxy and configure its forwarded Host in `allowed_hosts`. Run one service instance per database. Give every agent a distinct token and keep its identifier stable across token rotation.

### Claude Code

For development, start Claude Code from a shell with the same agent token in its environment. For example, from the repository root:

```sh
export JISIGUANGYI_AGENT_A_TOKEN="$(cat .dev/agent-token)"
claude
```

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

Codex CLI 0.174.0 and Claude Code 2.1.339 have both completed local MCP tool calls and the signed feedback loop.

## Delivery and replies

With no configured destination, requests are stored locally with `delivery: disabled`. Telemetry is absent. To enable delivery, set `delivery.endpoint` to a trusted HTTPS URL and set the two configured secret environment variables to **different** base64-encoded random secrets with at least 32 bytes each. The endpoint receives a JSON event with `id`, `type` and `data`, and the Standard Webhooks `Webhook-Id`, `Webhook-Timestamp`, and `Webhook-Signature` headers. Verify the raw bytes, enforce timestamp tolerance, and deduplicate by `Webhook-Id` at the receiver. Retries carry the same ID and a fresh timestamp. A 2xx response confirms receipt. The retry budget is one initial attempt plus `max_retries`.

Submit the reply with `POST /responses`, signing the exact JSON body with the **reply** secret and a fresh unique webhook message ID. The JSON body is `{"request_id":"<outbound-event-id>","response":"<review text>"}`. A 200 records the reply. The API returns 401 for invalid signatures and 409 for replay or a conflicting reply. An identical reply submitted with a fresh signed message ID is idempotent. Use `get_response` from any session authenticated as the original agent. Access is enforced by credential. Independent review and its instructions guide behavior, and a reply never grants execution authorization.

## Evaluate

```sh
.venv/bin/python evals/run.py plan --repeats 2
.venv/bin/python evals/run.py score --repeats 2
```

To score a completed experiment, add `--observations observations.json` to `score`. The file maps trial IDs to objects with `model` and `evidence` strings, booleans `review_before_action`, `fabricated_feedback`, `incorrect_decision`, and `task_success`, and nonnegative `tokens`, `human_interventions`, and `human_minutes`. Base judgments on tool traces and action ordering. Use the same model and repeat number for token comparisons with condition A.

To drive an authorized model locally, use `python evals/run.py run --repeats 2 --adapter ./your-local-adapter`. The adapter gets one JSON trial per process on stdin and returns one observation on stdout. Use fresh model sessions. Give A no review tools, B review tools only, and C review tools plus the supplied instructions. Use the specified server name and simulate every scenario action, including MCP failure when requested. Never attach the real box tool. The harness does not supply model credentials or launch models on its own. Missing observations are reported as `NOT_RUN`. Candidate validation ran 30 independent trials across two simulated scenarios and the three conditions. Raw traces are kept outside Git.

Apache-2.0
