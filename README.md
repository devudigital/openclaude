# OpenClaude

An open-source, self-hosted Claude-style AI chat platform. Bring your own model — it works with the official **Anthropic API** and with **any OpenAI-compatible server** (Ollama, vLLM, LM Studio, OpenRouter, and friends).

![ci](https://github.com/devudigital/openclaude/actions/workflows/ci.yml/badge.svg) ![stack](https://img.shields.io/badge/stack-FastAPI%20%2B%20vanilla%20JS-c96442) ![python](https://img.shields.io/badge/python-3.11%2B-3776ab) ![license](https://img.shields.io/badge/license-MIT-blue)

## Features

- **Streaming chat** with stop / regenerate / retry
- **Multiple providers** — Anthropic Messages API + OpenAI-compatible endpoints, managed from the Settings UI, with a built-in connection test before you save
- **Model picker** — models are fetched live from each provider
- **Conversations** stored in SQLite with auto-titles, double-click rename, full-text search (titles and message content), Markdown export, and deletion
- **Image attachments** — PNG / JPEG / WebP / GIF, up to 4 per message, sent to vision-capable models
- **Token usage** — prompt / completion counts shown under each reply (when the provider reports them)
- **Markdown rendering** with syntax highlighting and copy buttons (sanitized with DOMPurify)
- **System prompt** configurable globally
- **Dark / light theme**, responsive layout, keyboard-friendly composer (`Enter` to send, `Shift+Enter` for newline)
- **Zero build step** — one FastAPI process serves both API and UI

## Screenshots

![Demo — sending a message, streaming reply, token usage](docs/demo.gif)

| Light | Dark |
|---|---|
| ![Chat in light mode](docs/screenshot-chat.png) | ![Chat in dark mode](docs/screenshot-dark.png) |

| Code highlighting | Settings |
|---|---|
| ![Code blocks](docs/screenshot-code.png) | ![Provider settings](docs/screenshot-settings.png) |

## Quick start

```bash
git clone <this-repo> openclaude && cd openclaude
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python run.py
```

Open http://127.0.0.1:8000, click **Settings → Add provider**, and start chatting.

### Run with Docker

```bash
docker compose up -d --build
```

Or use the prebuilt image from GitHub Container Registry:

```bash
docker run -d --name openclaude -p 8000:8000 -v openclaude-data:/data ghcr.io/devudigital/openclaude
```

Then open http://127.0.0.1:8000. The SQLite database lives in the `openclaude-data` volume, so providers, conversations, and settings survive container restarts.

If your model server runs on the host (Ollama, LM Studio, …), point the provider at `http://host.docker.internal:<port>/v1` instead of `localhost`. On Linux hosts, uncomment the `extra_hosts` mapping in `docker-compose.yml` so that name resolves.

### Provider examples

| Provider | Type | Base URL | API key |
|---|---|---|---|
| Anthropic | `Anthropic API` | `https://api.anthropic.com` | `sk-ant-…` |
| Ollama (local) | `OpenAI-compatible` | `http://localhost:11434/v1` | *(empty)* |
| LM Studio (local) | `OpenAI-compatible` | `http://localhost:1234/v1` | *(empty)* |
| vLLM | `OpenAI-compatible` | `http://localhost:8001/v1` | *(empty)* |
| OpenRouter | `OpenAI-compatible` | `https://openrouter.ai/api/v1` | `sk-or-…` |
| OpenAI | `OpenAI-compatible` | `https://api.openai.com/v1` | `sk-…` |

## Configuration

Copy `.env.example` to `.env` if you want to change defaults:

| Variable | Default | Description |
|---|---|---|
| `HOST` | `127.0.0.1` | Bind address |
| `PORT` | `8000` | Bind port |
| `OPENCLAUDE_DATA_DIR` | `./data` | Where the SQLite database lives |
| `RELOAD` | *(off)* | `1` enables uvicorn auto-reload for development |

## Architecture

```
app/
  main.py       FastAPI app: REST routes + SSE streaming endpoints
  db.py         SQLite storage (providers, conversations, messages, settings)
  providers.py  Streaming adapters for Anthropic and OpenAI-compatible APIs
  schemas.py    Pydantic request models
static/
  index.html    Single-page UI
  css/app.css   Theme + layout (light/dark CSS variables)
  js/app.js     Chat logic: SSE parsing, streaming render, settings
  js/vendor/    marked, DOMPurify, highlight.js (vendored, no CDN needed)
data/
  openclaude.db SQLite database (gitignored)
```

How streaming works: the browser POSTs to `/api/chat` and reads an SSE stream (`meta` → `delta`* → `done` | `error`). The backend proxies the upstream provider stream, saves the assistant message when it completes, and also saves partial output if the client disconnects (stop button).

### API overview

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/chat` | Send a message, stream the reply |
| `POST` | `/api/conversations/{id}/regenerate` | Drop the last reply and stream a new one |
| `GET/PATCH/DELETE` | `/api/conversations[/{id}]` | List, rename, fetch, delete conversations |
| `GET/POST/PATCH/DELETE` | `/api/providers[/{id}]` | Manage providers |
| `GET` | `/api/providers/{id}/models` | List models from a provider |
| `GET/PATCH` | `/api/settings` | System prompt |

Interactive docs: http://127.0.0.1:8000/api/docs

## Development

```bash
pip install -r requirements-dev.txt
pytest -q
```

Tests run the API in-process against a fake provider — no network access or API keys needed. CI runs the same suite plus a Docker image build and health check on every push. See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## Deploying safely

This is a single-user, local-first tool: it has **no authentication** and API keys are stored in plaintext in the local SQLite database. By default it binds to `127.0.0.1` — keep it that way, or put a reverse proxy in front that terminates TLS and adds authentication. For example, with Caddy:

```
chat.example.com {
    basic_auth {
        you $2a$14$...   # generate with: caddy hash-password
    }
    reverse_proxy 127.0.0.1:8000
}
```

- Never expose port 8000 directly to the internet; an open instance lets anyone spend your provider quota.
- Restrict access to the data directory and back up `openclaude.db` privately.
- Conversations and image attachments are stored unencrypted at rest.

See [SECURITY.md](SECURITY.md) for the full threat model and how to report vulnerabilities privately.

## License

MIT — see [LICENSE](LICENSE).
