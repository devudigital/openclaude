# Security Policy

## Supported versions

Security fixes land on `main` and in the latest tagged release. Please reproduce issues against the newest release before reporting.

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Use GitHub's private reporting instead:

1. Go to the repository's **Security** tab → **Report a vulnerability** (private security advisory).
2. Include the affected version/commit, reproduction steps, and the impact you expect.

You can expect an initial response within a few days. Once a fix is available we'll publish an advisory and credit you unless you prefer to stay anonymous.

## Threat model and known limitations

OpenClaude is a **single-user, local-first** application. It intentionally ships without authentication:

- **No authentication or authorization.** Anyone who can reach the HTTP port has full control of providers, keys, conversations, and settings.
- **Bind address.** The default is `127.0.0.1`. Do not expose it directly to the internet; put TLS and authentication (e.g. a reverse proxy with basic auth or SSO) in front of it — see "Deploying safely" in the README.
- **Secrets at rest.** Provider API keys are stored in plaintext in the local SQLite database (`data/openclaude.db`). Protect that file and its backups.
- **No rate limiting.** An exposed instance can be used to burn your provider quota.
- **No encryption of conversations.** Messages and image attachments are stored unencrypted in SQLite.
- **Markdown rendering** is sanitized with DOMPurify, and provider output is always treated as untrusted HTML.

If any of these do not fit your deployment, add the missing layer (auth proxy, disk encryption, network isolation) before exposing the app beyond localhost.
