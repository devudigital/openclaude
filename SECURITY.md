# Security Policy

## Supported versions

Security fixes land on `main` and in the latest tagged release. Please reproduce issues against the newest release before reporting.

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Use GitHub's private reporting instead:

1. Go to the repository's **Security** tab → **Report a vulnerability** (private security advisory).
2. Include the affected version/commit, reproduction steps, and the impact you expect.

You can expect an initial response within a few days. Once a fix is available we'll publish an advisory and credit you unless you prefer to stay anonymous.

## Threat model and known limitations

Maya is a **single-user, local-first** application. Authentication is a single shared password that is off by default:

- **One shared password, no accounts.** Set `MAYA_PASSWORD` to lock the UI and API. There are no per-user accounts, roles, or audit logs; anyone with the password has full control of providers, keys, conversations, and settings. Without the variable, there is no authentication at all.
- **Bind address.** The default is `127.0.0.1`. Before exposing it beyond localhost (tunnel, port forward, VPS), set `MAYA_PASSWORD`. For anything beyond personal use, add TLS and a real auth layer (reverse proxy with SSO, Cloudflare Access) in front — see "Put Maya online" and "Deploying safely" in the README.
- **Secrets at rest.** Provider API keys are stored in plaintext in the local SQLite database (`data/openclaude.db`). Protect that file and its backups.
- **No rate limiting.** An exposed instance — even with a password — can be used to burn your provider quota, including the free image service.
- **No encryption of conversations.** Messages, uploaded documents, and generated images are stored unencrypted in SQLite.
- **Markdown rendering** is sanitized with DOMPurify, and provider output is always treated as untrusted HTML.
- **Third-party calls.** Image prompts go to Pollinations; chat content goes to whichever provider you configure.

If any of these do not fit your deployment, add the missing layer (auth proxy, disk encryption, network isolation) before exposing the app beyond localhost.
