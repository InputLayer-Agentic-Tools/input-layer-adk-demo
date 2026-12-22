"""Receives the InputLayer webhook, for an agent that has a public https address.

InputLayer waits up to 20 seconds and tries 8 times, so the answer goes out before the
agent runs. The notice has no answers: they are read with the API key.
"""

import hashlib
import hmac
import logging
import os
import time

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from .bridge import InterviewBridge

logger = logging.getLogger(__name__)

MAX_AGE_SECONDS = 5 * 60

router = APIRouter()


def verify(secret: str, timestamp: str, signature: str, body: bytes) -> bool:
    if not secret or not timestamp.isascii() or not timestamp.isdigit():
        return False
    if abs(time.time() - int(timestamp)) > MAX_AGE_SECONDS:
        return False
    digest = hmac.new(
        secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(f"sha256={digest}".encode(), signature.encode())


@router.post("/inputlayer-webhook")
async def receive(request: Request, background: BackgroundTasks) -> dict:
    body = await request.body()
    valid = verify(
        os.getenv("INPUTLAYER_WEBHOOK_SECRET", ""),
        request.headers.get("X-InputLayer-Timestamp", ""),
        request.headers.get("X-InputLayer-Signature", ""),
        body,
    )
    if not valid:
        raise HTTPException(status_code=401, detail="Invalid signature")
    interview_id = (await request.json())["data"]["interview_request_id"]
    background.add_task(_resume, request.app.state.bridge, interview_id)
    return {}


async def _resume(bridge: InterviewBridge, interview_id: int) -> None:
    try:
        said = await bridge.resume_if_answered(interview_id)
    except Exception:
        # The interview goes back to waiting. `python -m app.main watch` recovers it.
        logger.exception("Interview %s: the agent was not resumed", interview_id)
        return
    logger.info("Interview %s: %s", interview_id, said or "nothing to resume")
