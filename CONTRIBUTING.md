# Contributing to Maya

Thanks for taking the time to contribute!

## Getting started

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python run.py               # http://127.0.0.1:8000
```

## Running tests

```bash
pytest -q
```

The suite runs the API in-process against a fake provider, so no network access or API keys are needed. Please make sure it is green before opening a pull request.

## Guidelines

- Keep pull requests small and focused — one change per PR.
- The frontend has **no build step** and no npm toolchain: plain HTML/CSS/JS with vendored libraries. Please keep it that way.
- Never commit API keys, `MAYA_PASSWORD`, the `.env` file, or the `data/` directory (all gitignored).
- Match the existing code style: small modules, no unnecessary dependencies, no comments that restate the code.
- Add or update tests in `tests/` when you change API behavior.

## Reporting bugs

Open an issue using the bug report template. Include your provider type (Anthropic, Ollama, LM Studio, …), the steps to reproduce, and any relevant logs — but never paste API keys.
