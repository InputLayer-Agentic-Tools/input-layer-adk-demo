"""Notices that a run paused for an interview, however the run was started.

A plugin sees the events of every entry point: the terminal, `/run_sse`, the ADK web UI
and the Pub/Sub trigger. Without it, only runs started by our own code would be resumed.
"""

from google.adk.agents.invocation_context import InvocationContext
from google.adk.events.event import Event
from google.adk.plugins.base_plugin import BasePlugin

from .store import Pending, PendingStore

INTERVIEW_KEY = "interview_request_id"


class InterviewPlugin(BasePlugin):
    def __init__(self, store: PendingStore):
        super().__init__(name="inputlayer_interviews")
        self.store = store

    async def on_event_callback(
        self, *, invocation_context: InvocationContext, event: Event
    ) -> None:
        # A LongRunningFunctionTool has the interview in its pending result, and a
        # RequestInput in the payload of its function call.
        found = [(r.id, r.name, r.response) for r in event.get_function_responses()]
        for call in event.get_function_calls():
            if call.id in (event.long_running_tool_ids or ()):
                found.append((call.id, call.name, (call.args or {}).get("payload")))

        session = invocation_context.session
        for call_id, name, interview in found:
            if isinstance(interview, dict) and INTERVIEW_KEY in interview:
                await self.store.save(
                    Pending(
                        interview_id=int(interview[INTERVIEW_KEY]),
                        user_id=session.user_id,
                        session_id=session.id,
                        call_id=call_id,
                        call_name=name,
                    )
                )
