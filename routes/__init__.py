"""Flask blueprints and session helpers for VideoMind AI."""

import secrets
from flask import session


def get_or_create_session_id() -> str:
    """Ensure every browser session has a secure random ownership identifier."""
    sid = session.get("sid")
    if not sid or not isinstance(sid, str):
        sid = secrets.token_urlsafe(24)
        session["sid"] = sid
    return sid
