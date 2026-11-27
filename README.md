<p align="left"><img src="docs/logo.svg" width="64" height="64" alt="Maya logo"></p>

# Maya

An open-source, self-hosted AI assistant with a Claude-style chat experience. Bring your own model — it works with the official **Anthropic API** and with **any OpenAI-compatible server** (Ollama, vLLM, LM Studio, OpenRouter, and friends). Maya can also draw images, read your documents, listen to your voice, and read replies aloud.

The repository, Docker image, and data directory keep the original `openclaude` name for compatibility. The product you run is **Maya**.

![ci](https://github.com/devudigital/openclaude/actions/workflows/ci.yml/badge.svg) ![stack](https://img.shields.io/badge/stack-FastAPI%20%2B%20vanilla%20JS-c96442) ![python](https://img.shields.io/badge/python-3.11%2B-3776ab) ![license](https://img.shields.io/badge/license-MIT-blue)

## Features

- **Streaming chat** with stop / regenerate / retry, and a retry button when a request fails
- **Multiple providers** — Anthropic Messages API + OpenAI-compatible endpoints, managed from the Settings UI, with a built-in connection test before you save
- **Model picker** — models are fetched live from each provider
- **Image generation** — type `/image a cozy cabin in snowy mountains…` and Maya draws it. Uses the free, keyless [Pollinations](https://pollinations.ai) API; set `POLLINATIONS_API_KEY` if you need more throughput
- **Document uploads** — PDF, Word (`.docx`), Markdown, plain text, CSV, and JSON. Text is extracted on the server (pypdf, python-docx) and fed to the model, up to 3 documents per message
- **Image attachments** — PNG / JPEG / WebP / GIF, up to 4 per message, sent to vision-capable models
- **Voice** — dictate messages with the microphone (Web Speech API) and have Maya read replies aloud
- **Optional password lock** — set `MAYA_PASSWORD` and every page and API call requires sign-in; a must-have before you expose Maya online
- **Conversations** stored in SQLite with auto-titles, double-click rename, full-text search (titles and message content), Markdown export, and deletion
- **Token usage** — prompt / completion counts shown under each reply (when the provider reports them)
- **Markdown rendering** with syntax highlighting and copy buttons (sanitized with DOMPurify)
- **System prompt** configurable globally
- **Dark / light theme**, responsive layout, keyboard-friendly composer (`Enter` to send, `Shift+Enter` for newline)
- **Zero build step** — one FastAPI process serves both API and UI

## Screenshots

![Demo — documents, generated images, streaming reply](docs/demo.gif)

| Document analysis | Image generation |
|---|---|
| ![Chat with a document attachment](docs/screenshot-chat.png) | ![Generated image](docs/screenshot-image.png) |

| Code highlighting | Settings |
|---|---|
| ![Code blocks](docs/screenshot-code.png) | ![Provider settings](docs/screenshot-settings.png) |

| Password lock | Dark mode |
|---|---|
| ![Login screen](docs/screenshot-login.png) | ![Chat in dark mode](docs/screenshot-dark.png) |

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
| `MAYA_PASSWORD` | *(empty)* | Password lock for the web UI. Empty disables sign-in. **Set this before exposing Maya through a tunnel** |
| `POLLINATIONS_API_KEY` | *(empty)* | Optional key for image generation; lifts the free-tier limit |

## Put Maya online

The simplest way to share Maya is a [Cloudflare quick tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/). It needs no account and gives you an HTTPS URL in seconds.

1. **Set a password first.** In `.env`:

   ```env
   MAYA_PASSWORD=pick-something-long-and-random
   ```

   Restart `python run.py`. Without it, anyone with the URL could use your providers and read your conversations.

2. **Start Maya** on the machine that has your model and data:

   ```bash
   python run.py
   ```

3. **Start the tunnel** (install `cloudflared` first):

   ```bash
   cloudflared tunnel --url http://127.0.0.1:8000
   ```

   Share the printed `https://….trycloudflare.com` URL. Visitors land on Maya's unlock screen.

Caveats of quick tunnels:

- The machine running Maya must stay on; closing it takes the site down.
- The URL is random and changes every time `cloudflared` restarts. For a stable address, use a [named tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/) with your own domain.
- Traffic passes through Cloudflare, which terminates TLS for browsers. If that is not acceptable, use your own reverse proxy instead.
- Watch the free image service: it allows **one image per 45 seconds per network** (HTTP 402). Pollinations keys lift the limit.

## Architecture

```
app/
  main.py         FastAPI app: REST routes + SSE streaming + password gate
  db.py           SQLite storage (providers, conversations, messages, settings)
  providers.py    Streaming adapters for Anthropic and OpenAI-compatible APIs
  attachments.py  Image passthrough + PDF/DOCX/text extraction
  images.py       Image generation via Pollinations
  schemas.py      Pydantic request models
static/
  index.html      Single-page UI
  login.html      Password unlock screen
  css/app.css     Theme + layout (light/dark CSS variables)
  js/app.js       Chat logic: SSE parsing, streaming render, settings, voice, uploads
  js/vendor/      marked, DOMPurify, highlight.js (vendored, no CDN needed)
data/
  openclaude.db   SQLite database (gitignored)
```

How streaming works: the browser POSTs to `/api/chat` and reads an SSE stream (`meta` → `delta`* → `done` | `error`). The backend proxies the upstream provider stream, saves the assistant message when it completes, and also saves partial output if the client disconnects (stop button). Documents are converted to plain text before the request leaves the server, so any text model can read them.

### API overview

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/chat` | Send a message (with optional images/documents), stream the reply |
| `POST` | `/api/conversations/{id}/regenerate` | Drop the last reply and stream a new one |
| `POST` | `/api/images` | Generate an image from a prompt, save it as a conversation |
| `GET/PATCH/DELETE` | `/api/conversations[/{id}]` | List, rename, fetch, delete conversations |
| `GET/POST/PATCH/DELETE` | `/api/providers[/{id}]` | Manage providers |
| `GET` | `/api/providers/{id}/models` | List models from a provider |
| `GET/PATCH` | `/api/settings` | System prompt; reports whether a password is set |
| `POST` | `/api/login` / `/api/logout` | Sign in / sign out (password lock) |
| `GET` | `/api/health` | Liveness probe (public) |

Interactive docs: http://127.0.0.1:8000/api/docs (behind the password when one is set).

## Development

```bash
pip install -r requirements-dev.txt
pytest -q
```

Tests run the API in-process against a fake provider — no network access or API keys needed. CI runs the same suite plus a Docker image build and health check on every push. See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## Deploying safely

Maya is a **single-user, local-first** application. By default it binds to `127.0.0.1` and has no sign-in.

- **Always set `MAYA_PASSWORD` before exposing it** (tunnel, port forward, VPS). The password is stored in `.env`, which is gitignored — never commit it or paste it into a public issue.
- Provider API keys are stored in plaintext in the local SQLite database (`data/openclaude.db`). Protect that file and its backups.
- Conversations, images, and documents are stored unencrypted at rest.
- The password gate is a single shared secret, not multi-user accounts or rate limiting. If you need more, put a proper auth layer (reverse proxy with SSO, Cloudflare Access) in front of it.
- Image generation sends your prompts to Pollinations (a third-party service). Document text never leaves your server except as part of the model request you choose to send.

See [SECURITY.md](SECURITY.md) for the full threat model and how to report vulnerabilities privately.

## License

MIT — see [LICENSE](LICENSE).
