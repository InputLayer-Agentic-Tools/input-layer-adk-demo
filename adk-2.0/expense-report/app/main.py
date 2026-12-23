"""Runs the demo from the terminal.

start: runs the agent until it pauses, prints the link of the interview and exits.
watch: waits for the answers and resumes the agent, in a new process.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # before the modules that read the settings

import httpx  # noqa: E402
from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions.database_session_service import (  # noqa: E402
    DatabaseSessionService,
)

from app.agent import app as adk_app  # noqa: E402
from app.inputlayer import InputLayerClient, RateLimited  # noqa: E402
from app.run import DATA, AlreadyClaimed, ExpenseRunner  # noqa: E402

POLL_SECONDS = 15


def show(state: dict) -> None:
    print(f"\n{state.get('said', '')}", flush=True)
    if path := state.get("report_path"):
        print(f"\nReport: {Path(path).as_uri()}")
    elif url := state.get("interview_url"):
        print(
            f"\nPaused. {state['report']['employee']} answers here:\n{url}", flush=True
        )


async def watch(runner: ExpenseRunner) -> None:
    print(f"Checking every {POLL_SECONDS} s. Ctrl+C stops.")
    while waiting := await runner.waiting():
        pause = POLL_SECONDS
        for interview_id in waiting:
            try:
                state = await runner.resume(interview_id)
            except AlreadyClaimed as error:
                print(f"Interview {interview_id}: left to another process ({error}).")
            except RateLimited as error:
                pause = max(pause, error.retry_after)
            except httpx.TransportError as error:
                print(f"No connection, trying again: {error!r}")
            else:
                if state:
                    show(state)
        if await runner.waiting():
            await asyncio.sleep(pause)
    print("\nNo interview is waiting.")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", help="check an expense report")
    start.add_argument("report", nargs="?", type=Path, default=DATA / "report.json")
    commands.add_parser("watch", help="resume the agent when the employee answers")
    arguments = parser.parse_args()

    url = os.getenv("DATABASE_URL") or "sqlite+aiosqlite:///demo.db"
    sessions = DatabaseSessionService(db_url=url)
    runner = ExpenseRunner(
        Runner(app=adk_app, session_service=sessions), InputLayerClient()
    )
    if arguments.command == "start":
        state = await runner.start(json.loads(arguments.report.read_text()))
        show(state)
        if not state.get("report_path"):
            print("\nThis process ends now. Then run: uv run python -m app.main watch")
    else:
        await watch(runner)


if __name__ == "__main__":
    asyncio.run(main())
