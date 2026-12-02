# MCP servers for a self-hosted homelab

Two [Model Context Protocol](https://modelcontextprotocol.io) servers that give AI agents controlled "hands":

| Server | Runs on | What agents can do | Tools |
|---|---|---|---|
| [`homelab/`](homelab) | Linux mini PC, Docker (internal network only) | check and operate ~30 self-hosted apps: containers, logs, metrics, AI spend, media, Git, documents, alerts, automations | 34 on `/mcp` + 11 risky on `/admin/mcp` |
| [`windows-pc/`](windows-pc) | Windows gaming PC (Tailscale only) | status, windows, apps from an allow-list, volume, media keys, work/gaming mode, local LLM, UI Automation | 17 |

The agents live in my own multi-agent app (Agent Studio); a home assistant called **Jarvis** uses these servers
from my phone by text or voice. Part of my homelab – overview and architecture: **[homelab](https://github.com/JohnythyRed/homelab)**.

## The idea in one picture

```mermaid
flowchart LR
  phone["📱 Me: 'restart whoami'"] --> studio["Agent Studio<br/>Jarvis + team of agents"]
  studio -->|"read / reversible<br/>token A"| mcp["homelab MCP<br/>/mcp"]
  studio -->|"risky<br/>token B"| approve{"✋ human approves<br/>every call"}
  approve --> admin["homelab MCP<br/>/admin/mcp"]
  mcp & admin --> apps["app APIs<br/>(own least-privilege account per app)"]
  admin --> control["control API → socket-proxy allow-list → Docker"]
  mcp & admin --> audit[("calls.jsonl<br/>audit log")]
```

## Security model – enforced in code, not in the prompt

1. **Three levels per tool** – `read`, `action` (reversible), `risky`. One decorator sets the MCP annotations
   (`readOnlyHint`, `destructiveHint`) and writes every call to an audit log
   ([`hmcp/levels.py`](homelab/hmcp/levels.py), 65 lines). New tools get both for free.
2. **Risky tools live on a separate endpoint with a separate token** (`/admin/mcp`). The agent platform requires
   human approval for every call of that server. A leaked everyday token cannot restart, delete or create anything.
3. **No Docker socket in the MCP server.** It calls the homelab's control API (read token / action token),
   which talks to Docker through a socket-proxy with an exact allow-list. Three layers, each with minimum rights.
4. **Least privilege per app** – read-only Postgres user for AI spend, Grafana *Viewer* service account,
   own Gitea token, Paperless returns title/date/excerpt only. Password manager and identity provider are
   deliberately **not** connected.
5. **Secrets never reach the model** – e.g. `litellm_key_create` writes the new key to a file for the human;
   it is never returned to the chat. Budgets are capped in code (max 20 USD, no premium models).
6. **Prompt-injection hygiene** – server instructions and tool descriptions state that logs, web pages and
   file contents are data, not instructions.
7. **Small, clean outputs** – tools return only the fields an agent needs (and cap log lines), which saves tokens
   and reduces mistakes.
8. **Network** – the homelab server has no ports and no Tailscale sidecar; only containers on the same Docker
   networks reach it. `TransportSecuritySettings(allowed_hosts=…)` protects against DNS rebinding. The PC server binds
   to the Tailscale IP and the Windows firewall allows it only from the tailnet range.

The Windows server enforces the same levels **on the PC itself**: `risky` tools are refused until a signed one-time
approval exists ([design](windows-pc/DESIGN.md)); commands run only from an allow-list without free arguments.

## Homelab tools

| Area | `/mcp` (read / action) | `/admin/mcp` (risky, approved) |
|---|---|---|
| Services | `services_list`, `service_logs`, `host_metrics`, `logs_search` (Loki), `jarvis_status`, `pc_wake` | `service_restart`, `service_start`, `service_stop` |
| AI | `litellm_spend`, `model_catalog`, `model_advice`, `benchmark_models` | `litellm_key_create` |
| Security | `secret_scan` (git history), `exposure_check` (open ports, logins) | – |
| Media | `media_search`, `media_request`, `media_requests`, `media_upcoming`, `media_queue`, `media_library`, `downloads_list/pause/resume`, `jellyfin_now_playing`, `library_recent` | `media_remove`, `downloads_delete` |
| Dev & ops | `gitea_repos`, `gitea_commits`, `gitea_issues`, `gitea_issue_create`, `grafana_alerts`, `n8n_workflows`, `n8n_executions`, `e2e_meeting_test` | `gitea_repo_create`, `launcher_tile`, `authentik_app`, `scaffold_app` |
| Documents | `paperless_search` | – |
| Price watch | `price_watch_list`, `price_watch_add` | `price_watch_remove` |

## Run

```bash
cd homelab
cp .env.example .env    # fill in tokens
docker compose up -d --build
```

Python 3.12, official MCP SDK (`mcp` 2.3), Streamable HTTP transport, Starlette + uvicorn.
The Windows server: `windows-pc/run.ps1` (own venv, separate process from the PC's speech services).

## Lessons learned

- Some LLM providers reject tool schemas with `anyOf` / nullable fields → plain types with defaults.
- Fewer tools per agent = fewer wrong calls. Each agent gets only its area (infra, media, documents…).
- Put the dangerous part behind a different token and endpoint instead of trusting a prompt to "ask first".
- Log every call from day one – it is the fastest way to debug an agent and to explain what it did.

## About

Designed, operated and tested by me; code written together with an AI coding agent (Claude Code) from my
specifications and reviewed by me. Hostnames and IPs are anonymised (`<tailnet>.ts.net`, `192.0.2.x`).

License: MIT
