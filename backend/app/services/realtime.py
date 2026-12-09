"""Real-time events over the API Gateway WebSocket API (SRS 6.9, FR-Q-04, NFR-02).

Connection ids live in `ws_connections`. Without a WebSocket endpoint (local development) the
push is a no-op and the frontend falls back to polling, which also keeps it working on
networks that drop WebSockets.
"""

from __future__ import annotations

import json
import logging
import uuid
from functools import lru_cache
from typing import Any

import boto3
from botocore.exceptions import ClientError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import after_commit
from app.models import WsConnection

log = logging.getLogger("tiragn.realtime")


@lru_cache
def _client(endpoint: str):  # noqa: ANN202
    return boto3.client(
        "apigatewaymanagementapi", region_name=get_settings().aws_region, endpoint_url=endpoint
    )


def push(db: Session, user_ids: list[uuid.UUID], event: str, payload: dict[str, Any]) -> int:
    """Queue one event for every open connection of these users; it is sent after commit, so a
    browser that reloads on the event reads the new state. Returns the number of connections."""
    endpoint = get_settings().websocket_endpoint_url
    if not endpoint or not user_ids:
        return 0
    conns = list(
        db.scalars(select(WsConnection.connection_id).where(WsConnection.user_id.in_(user_ids))).all()
    )
    if not conns:
        return 0
    data = json.dumps({"event": event, "data": payload}, default=str).encode()
    after_commit(db, lambda: _send(endpoint, conns, data, event))
    return len(conns)


def _send(endpoint: str, conns: list[str], data: bytes, event: str) -> None:
    gone = []
    for cid in conns:
        try:
            _client(endpoint).post_to_connection(ConnectionId=cid, Data=data)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in {"GoneException", "410"}:
                gone.append(cid)
            else:
                log.warning("websocket push failed", extra={"event": event})
    if gone:
        from app.db import session_scope

        with session_scope() as db:
            db.execute(delete(WsConnection).where(WsConnection.connection_id.in_(gone)))
