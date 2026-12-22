"""The database that keeps the sessions of the paused agents."""

import functools
import os
from urllib.parse import quote

from google.adk.sessions.database_session_service import DatabaseSessionService

_AGENT_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)


def database_url() -> str:
    """Cloud SQL when deployed, else a local SQLite file.

    A paused agent needs a session that survives the process, so the in-memory
    service is not an option, not even locally.
    """
    db_user = os.environ.get("DB_USER", "postgres")
    db_name = os.environ.get("DB_NAME", "postgres")
    db_pass = os.environ.get("DB_PASS")
    instance_connection_name = os.environ.get("INSTANCE_CONNECTION_NAME")

    if instance_connection_name and db_pass:
        # URL-encode credentials/instance; '[' would otherwise trigger IPv6 parsing.
        encoded_user = quote(db_user, safe="")
        encoded_pass = quote(db_pass, safe="")
        encoded_instance = instance_connection_name.replace(":", "%3A")
        return (
            f"postgresql+asyncpg://{encoded_user}:{encoded_pass}@"
            f"/{db_name}?host=/cloudsql/{encoded_instance}"
        )
    return os.environ.get("DATABASE_URL") or f"sqlite+aiosqlite:///{_AGENT_DIR}/demo.db"


@functools.cache
def get_session_service():
    """Process-wide session service shared across every serving surface."""
    return DatabaseSessionService(db_url=database_url())
