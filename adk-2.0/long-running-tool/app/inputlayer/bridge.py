"""Wakes up an ADK agent that is paused for an InputLayer interview.

ADK pauses the same way for a LongRunningFunctionTool and for a RequestInput: with a
function call that has no final answer. Sending a function response with the id of that
call, in the same session, continues the run.
"""

import asyncio
import logging
from collections.abc import Callable

from google.adk.runners import Runner
from google.genai import types

from .client import FINAL_STATUSES, InputLayerClient, RateLimited
from .store import PendingStore

logger = logging.getLogger(__name__)

POLL_SECONDS = 15

OnReply = Callable[[int, str], None]


class InterviewBridge:
    def __init__(self, runner: Runner, store: PendingStore, client: InputLayerClient):
        self.runner = runner
        self.store = store
        self.client = client

    async def start(self, user_id: str, session_id: str, text: str) -> str:
        """Runs the agent until it finishes or pauses. Returns what it said."""
        message = types.Content(role="user", parts=[types.Part(text=text)])
        return await self._run(user_id, session_id, message)

    async def resume_if_answered(self, interview_id: int) -> str | None:
        """Wakes the agent up if the interview is over. Safe to call more than once."""
        interview = await self.client.get_interview(interview_id)
        if interview["status"] not in FINAL_STATUSES:
            return None
        pending = await self.store.claim(interview_id)
        if pending is None:
            return None
        try:
            reply = _function_response(pending.call_id, pending.call_name, interview)
            said = await self._run(pending.user_id, pending.session_id, reply)
        except BaseException:
            await self.store.release(interview_id)
            raise
        await self.store.finish(interview_id)
        return said

    async def check(self, on_reply: OnReply) -> float:
        """Looks at each pending interview once. Returns the seconds a 429 asks to wait."""
        for interview_id in await self.store.waiting():
            try:
                said = await self.resume_if_answered(interview_id)
            except RateLimited as error:
                return error.retry_after
            except Exception:
                logger.exception("Interview %s: will try again", interview_id)
                continue
            if said is not None:
                on_reply(interview_id, said)
        return 0

    async def watch(self, on_reply: OnReply, interval: float = POLL_SECONDS) -> None:
        """Polls until nothing is pending. Needs no public address."""
        while await self.store.waiting():
            retry_after = await self.check(on_reply)
            if await self.store.waiting():
                await asyncio.sleep(max(interval, retry_after))

    async def _run(self, user_id: str, session_id: str, message: types.Content) -> str:
        said: list[str] = []
        async for event in self.runner.run_async(
            user_id=user_id, session_id=session_id, new_message=message
        ):
            # In ADK 2.x, a step with an output talks to the next step, not to the user.
            if event.partial or isinstance(getattr(event, "output", None), dict):
                continue
            for part in (event.content and event.content.parts) or []:
                if part.text and not part.thought:
                    said.append(part.text)
        return "\n".join(said)


def _function_response(call_id: str, name: str, response: dict) -> types.Content:
    part = types.Part(
        function_response=types.FunctionResponse(
            id=call_id, name=name, response=response
        )
    )
    return types.Content(role="user", parts=[part])
