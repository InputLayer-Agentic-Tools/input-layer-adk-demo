"""Runs the demo from the terminal.

start: runs the agent until it pauses, prints the link and exits.
watch: waits for the person and wakes the agent up, in a new process.
"""

import argparse
import asyncio
import uuid

from dotenv import load_dotenv
from google.adk.runners import Runner

from app.app_utils import services
from app.inputlayer.bridge import POLL_SECONDS, InterviewBridge
from app.inputlayer.client import InputLayerClient
from app.inputlayer.store import PendingStore

USER_ID = "demo-user"


async def start(bridge: InterviewBridge, text: str) -> None:
    session_id = uuid.uuid4().hex
    await bridge.runner.session_service.create_session(
        app_name=bridge.runner.app_name, user_id=USER_ID, session_id=session_id
    )
    print(await bridge.start(USER_ID, session_id, text))
    waiting = await bridge.store.waiting()
    if waiting:
        print(f"\nPaused, waiting for interview(s) {waiting}. This process ends now.")
        print("Answer at the link, then run: uv run python -m app.main watch")


def show(interview_id: int, said: str) -> None:
    print(f"\nInterview {interview_id} is over.\n{said}")


async def watch(bridge: InterviewBridge, once: bool) -> None:
    if once:
        await bridge.check(show)
    else:
        print(f"Checking the pending interviews every {POLL_SECONDS} s. Ctrl+C stops.")
        await bridge.watch(show)
    print(f"\nStill waiting: {await bridge.store.waiting() or 'nothing'}.")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start").add_argument("text")
    commands.add_parser("watch").add_argument(
        "--once", action="store_true", help="check once and exit, for a scheduled job"
    )
    arguments = parser.parse_args()

    from app.agent import app as adk_app

    store = PendingStore(services.database_url())
    runner = Runner(app=adk_app, session_service=services.get_session_service())
    bridge = InterviewBridge(runner, store, InputLayerClient())
    try:
        if arguments.command == "start":
            await start(bridge, arguments.text)
        else:
            await watch(bridge, arguments.once)
    finally:
        await store.close()


if __name__ == "__main__":
    load_dotenv()
    asyncio.run(main())
