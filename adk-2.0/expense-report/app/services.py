"""Where the sessions and the files live.

Both must survive the process: the agent resumes days later, maybe in another machine.
"""

import os

from google.adk.runners import Runner

from app.agent import app as adk_app
from app.inputlayer import InputLayerClient
from app.run import ExpenseRunner


def build_runner() -> ExpenseRunner:
    if engine_id := os.getenv("AGENT_ENGINE_ID"):
        from google.adk.artifacts.gcs_artifact_service import GcsArtifactService
        from google.adk.sessions.vertex_ai_session_service import VertexAiSessionService

        sessions = VertexAiSessionService(
            project=os.environ["GOOGLE_CLOUD_PROJECT"],
            location=os.environ["AGENT_ENGINE_LOCATION"],
            agent_engine_id=engine_id,
        )
        files = GcsArtifactService(bucket_name=os.environ["FILES_BUCKET"])
    else:
        from google.adk.artifacts.file_artifact_service import FileArtifactService
        from google.adk.sessions.database_session_service import DatabaseSessionService

        url = os.getenv("DATABASE_URL") or "sqlite+aiosqlite:///demo.db"
        sessions = DatabaseSessionService(db_url=url)
        files = FileArtifactService("output/files")
    runner = Runner(app=adk_app, session_service=sessions, artifact_service=files)
    return ExpenseRunner(runner, InputLayerClient())
