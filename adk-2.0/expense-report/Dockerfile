# One image for the two services. deploy.sh chooses which one each runs.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.13 /uv /bin/

WORKDIR /code
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra cloud --no-install-project

COPY app ./app
RUN useradd --create-home --uid 10001 appuser
USER appuser

ENV PATH="/code/.venv/bin:$PATH" PYTHONUNBUFFERED=1
CMD ["uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "8080"]
