"""The private service: runs the agent.

It has no login of its own. Cloud Run only lets in who has the role run.invoker: the
queue and you.
"""

import contextlib
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from app.inputlayer import InterviewRefused, RateLimited
from app.run import AlreadyClaimed
from app.services import build_runner

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.runner = build_runner()
    yield


app = FastAPI(lifespan=lifespan, title="Expense report agent")


@app.post("/reports")
async def start(report: dict[str, Any]) -> dict[str, Any]:
    state = await app.state.runner.start(report)
    return {k: state.get(k) for k in ("session_id", "interview_url", "said")}


@app.post("/interviews/{interview_id}/resume")
async def resume(interview_id: int) -> dict[str, Any]:
    """Any answer other than 2xx makes the queue try again later."""
    try:
        state = await app.state.runner.resume(interview_id)
    except AlreadyClaimed as error:
        if error.reason == "finished":
            return {"status": "finished"}
        # The other process can still fail, so the queue has to come back.
        raise HTTPException(status_code=503, detail=error.reason) from None
    except RateLimited as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except InterviewRefused as error:
        if error.payload.get("error") != "not_found":
            raise
        logger.warning("Interview %s is not of this agent", interview_id)
        return {"status": "not_found"}
    if state is None:
        return {"status": "not_ready"}
    logger.info("Interview %s: %s", interview_id, state.get("said"))
    return {"status": "resumed"}


@app.get("/reports/{session_id}", response_class=HTMLResponse)
async def show(session_id: str) -> str:
    report = await app.state.runner.report(session_id)
    if report is None:
        # The agent may have asked a second time, in a new interview.
        url = await app.state.runner.interview_url(session_id)
        raise HTTPException(
            status_code=404, detail={"status": "waiting", "interview_url": url}
        )
    return report
