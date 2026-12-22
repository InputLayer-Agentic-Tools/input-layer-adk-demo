# request-input

[How it was built](../README.md) · [How to run it, in full](../../README.md)

```bash
cp .env.example .env   # then fill in the two keys
uv sync
uv run python -m app.main start "Acme"
uv run python -m app.main watch
uv run pytest
```
