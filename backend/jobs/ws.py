"""API Gateway WebSocket $connect / $disconnect (SRS 6.9). Connection ids live in Postgres.

Browsers cannot set headers on a WebSocket, so the JWT comes as `?token=`; it is verified
exactly like an API request and is never logged.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select

from app.auth import verify_token
from app.db import session_scope
from app.errors import ApiError
from app.logging import configure_logging
from app.models import User, WsConnection

configure_logging()
log = logging.getLogger("tiragn.ws")


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    ctx = event.get("requestContext", {})
    route, cid = ctx.get("routeKey"), ctx.get("connectionId")
    if not cid:
        return {"statusCode": 400}
    if route == "$disconnect":
        with session_scope() as db:
            db.execute(delete(WsConnection).where(WsConnection.connection_id == cid))
        return {"statusCode": 200}
    if route == "$connect":
        token = (event.get("queryStringParameters") or {}).get("token", "")
        try:
            principal = verify_token(token)
        except ApiError:
            return {"statusCode": 401}
        with session_scope() as db:
            user = db.scalar(select(User).where(User.auth_user_id == principal.sub, User.status == "active"))
            if user is None:
                return {"statusCode": 403}
            db.merge(WsConnection(connection_id=cid, user_id=user.id))
        return {"statusCode": 200}
    return {"statusCode": 200, "body": "pong"}
