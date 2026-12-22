"""HTTP server for Cloud Run. Locally, app/main.py is enough."""

import contextlib
import os
from collections.abc import AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

from google.adk.cli.fast_api import get_fast_api_app  # noqa: E402
from google.adk.runners import Runner  # noqa: E402

from app.app_utils import services  # noqa: E402
from app.inputlayer import webhook  # noqa: E402, F401 (used by the line to uncomment)
from app.inputlayer.bridge import InterviewBridge  # noqa: E402
from app.inputlayer.client import InputLayerClient  # noqa: E402
from app.inputlayer.store import PendingStore  # noqa: E402

AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from app.agent import app as adk_app

    runner = Runner(app=adk_app, session_service=services.get_session_service())
    store = PendingStore(services.database_url())
    app.state.bridge = InterviewBridge(runner, store, InputLayerClient())
    yield
    await store.close()


app: FastAPI = get_fast_api_app(
    agents_dir=AGENT_DIR,
    web=True,
    session_service_uri=services.database_url(),
    lifespan=lifespan,
)

# Uncomment to be woken up by the InputLayer webhook instead of polling with
# `python -m app.main watch`. Set INPUTLAYER_WEBHOOK_SECRET too.
# app.include_router(webhook.router)
