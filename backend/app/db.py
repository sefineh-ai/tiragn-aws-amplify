"""Database engine and sessions.

Local: the Amplify Gen 3 local stack's Postgres with its password (.secrets/db_password).
Deployed: the branch's Postgres relay, logging in as amplify_admin with a short-lived token
minted from the Lambda's IAM role via AWS Sign-In (needs amplifygen3:Connect on the branch and
signin:CreateOAuth2Token). Tokens last up to an hour and the relay closes sessions after an
hour, so connections are recycled well before that.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings

log = logging.getLogger("tiragn.db")


class _RelayToken:
    """Caches the relay token and refreshes it 5 minutes before it expires."""

    def __init__(self, region: str) -> None:
        self._region = region
        self._token = ""
        self._expires = 0.0
        self._lock = threading.Lock()

    def get(self) -> str:
        with self._lock:
            if time.time() < self._expires - 300:
                return self._token
            import boto3

            resp = boto3.client("signin", region_name=self._region).create_oauth2_token_with_iam(
                grantType="client_credentials", resource="amplifygen3.amazonaws.com"
            )
            self._token = resp["accessToken"]
            self._expires = time.time() + int(resp.get("expiresIn", 900))
            return self._token


_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def build_engine(s: Settings) -> Engine:
    connect_args: dict[str, object] = {"connect_timeout": 10, "sslmode": s.db_sslmode}
    if s.db_sslmode == "verify-full":
        import certifi

        connect_args["sslrootcert"] = certifi.where()
    url = f"postgresql+psycopg://{s.db_user}@{s.db_host}:{s.db_port}/{s.db_name}"
    engine = create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=2,  # Lambda: one request at a time per container
        max_overflow=2,
    )
    token = _RelayToken(s.db_token_region) if s.db_auth == "iam" else None

    @event.listens_for(engine, "do_connect")
    def _password(_dialect, _conn_rec, _cargs, cparams):  # noqa: ANN001
        cparams["password"] = token.get() if token else s.db_password

    return engine


def get_engine() -> Engine:
    global _engine, _factory
    if _engine is None:
        _engine = build_engine(get_settings())
        _factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def set_engine(engine: Engine) -> None:
    """Used by tests to point the app at a throwaway database."""
    global _engine, _factory
    _engine = engine
    _factory = sessionmaker(bind=engine, expire_on_commit=False)


def _new_session() -> Session:
    get_engine()
    assert _factory is not None
    return _factory()


def get_session() -> Generator[Session]:
    """FastAPI dependency: one transaction per request, committed on success."""
    with session_scope() as session:
        yield session


@contextmanager
def session_scope() -> Generator[Session]:
    """One transaction, committed on success and rolled back on any error."""
    session = _new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# --------------------------------------------------------------------------- after-commit actions


def after_commit(db: Session, action: Callable[[], None]) -> None:
    """Run `action` only once this session's transaction has committed.

    Queue messages and WebSocket pushes go out after commit, so a worker or a browser that
    reacts at once reads the committed rows, never the state before the change. On rollback the
    actions are dropped. A failing action is logged, never raised: the data is already saved,
    and the 5-minute sweep re-sends anything a lost message left behind (jobs.timers).
    """
    db.info.setdefault("after_commit", []).append(action)


@event.listens_for(Session, "after_commit")
def _run_after_commit(session: Session) -> None:
    for action in session.info.pop("after_commit", []):
        try:
            action()
        except Exception:  # noqa: BLE001
            log.exception("after-commit action failed")


@event.listens_for(Session, "after_rollback")
def _drop_after_commit(session: Session) -> None:
    session.info.pop("after_commit", None)
