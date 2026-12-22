"""The switch from polling to the webhook is one commented line."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SERVER = Path(__file__).parents[2] / "app" / "fast_api_app.py"
SWITCH = "# app.include_router(webhook.router)"


@pytest.mark.parametrize(("uncommented", "status"), [(False, 404), (True, 401)])
def test_the_webhook_route_exists_only_when_uncommented(
    tmp_path, monkeypatch, uncommented, status
):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    source = SERVER.read_text()
    assert len(re.findall(f"^{re.escape(SWITCH)}$", source, re.M)) == 1
    if uncommented:
        source = source.replace(SWITCH, SWITCH.removeprefix("# "))
    module = {"__file__": str(SERVER), "__name__": "server"}
    exec(compile(source, str(SERVER), "exec"), module)

    with TestClient(module["app"]) as http:
        assert http.post("/inputlayer-webhook", json={}).status_code == status
