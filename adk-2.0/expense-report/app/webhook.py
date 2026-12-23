"""The public service: receives the InputLayer webhook and queues the resume.

It answers in milliseconds, and the queue keeps trying until the agent has finished. It
cannot read the sessions, the files or the API keys.
"""

import hashlib
import hmac
import os
import time

from fastapi import FastAPI, HTTPException, Request
from google.cloud import tasks_v2

MAX_AGE_SECONDS = 5 * 60
RESUME_SECONDS = 15 * 60

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.post("/inputlayer-webhook")
async def receive(request: Request) -> dict:
    body = await request.body()
    valid = verify(
        os.environ["INPUTLAYER_WEBHOOK_SECRET"],
        request.headers.get("X-InputLayer-Timestamp", ""),
        request.headers.get("X-InputLayer-Signature", ""),
        body,
    )
    if not valid:
        raise HTTPException(status_code=401, detail="Invalid signature")
    # The notice has no answers: the agent reads them when it claims the interview.
    await enqueue(int((await request.json())["data"]["interview_request_id"]))
    return {}


def verify(secret: str, timestamp: str, signature: str, body: bytes) -> bool:
    if not secret or not timestamp.isascii() or not timestamp.isdigit():
        return False
    if abs(time.time() - int(timestamp)) > MAX_AGE_SECONDS:
        return False
    signed = timestamp.encode() + b"." + body
    digest = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={digest}".encode(), signature.encode())


async def enqueue(interview_id: int) -> None:
    agent_url = os.environ["AGENT_URL"]
    task = tasks_v2.Task(
        dispatch_deadline={"seconds": RESUME_SECONDS},
        http_request=tasks_v2.HttpRequest(
            http_method=tasks_v2.HttpMethod.POST,
            url=f"{agent_url}/interviews/{interview_id}/resume",
            # Cloud Run checks this token before the request reaches the agent.
            oidc_token=tasks_v2.OidcToken(
                service_account_email=os.environ["QUEUE_SERVICE_ACCOUNT"],
                audience=agent_url,
            ),
        ),
    )
    async with tasks_v2.CloudTasksAsyncClient() as client:
        await client.create_task(parent=os.environ["TASKS_QUEUE"], task=task)
