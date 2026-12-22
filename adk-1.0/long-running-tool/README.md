# long-running-tool (ADK 1.x)

[How it was built](../README.md) · [How to run it, in full](../../README.md)

```bash
cp .env.example .env   # then fill in the two keys
uv sync
uv run python -m app.main start "Register Acme as a supplier"
uv run python -m app.main watch
uv run pytest
```
