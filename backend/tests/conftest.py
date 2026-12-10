"""Test fixtures: a real PostgreSQL 17 with the real migrations, real JWT verification (ES256,
local key), S3 mocked with moto, queue messages captured in memory.

Database: set TIRAGN_TEST_PG (default postgresql://postgres:test@127.0.0.1:55432) to a server
where the test may create and drop the `tiragn_test` database. Locally:
    docker run -d --name tiragn-test-pg -e POSTGRES_PASSWORD=test -p 127.0.0.1:55432:5432 postgres:17-alpine
The Amplify `auth` schema is stubbed with the two objects the migrations use: auth."user" and auth.uid().
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import pytest

PG = urlparse(os.environ.get("TIRAGN_TEST_PG", "postgresql://postgres:test@127.0.0.1:55432"))
os.environ.update(
    TIRAGN_ENVIRONMENT="test",
    TIRAGN_DB_HOST=PG.hostname or "127.0.0.1",
    TIRAGN_DB_PORT=str(PG.port or 5432),
    TIRAGN_DB_NAME="tiragn_test",
    TIRAGN_DB_USER=PG.username or "postgres",
    TIRAGN_DB_PASSWORD=PG.password or "",
    TIRAGN_DB_SSLMODE="disable",
    TIRAGN_AUTH_BASE_URL="http://auth.test",
    TIRAGN_S3_BUCKET="tiragn-test",
    TIRAGN_SCHEDULER_BACKEND="none",
    TIRAGN_NOTIFY_BACKEND="log",
    TIRAGN_TRANSLATE_BACKEND="none",
    TIRAGN_INGEST_QUEUE_URL="",
    TIRAGN_PDF_QUEUE_URL="",
    TIRAGN_NOTIFY_QUEUE_URL="",
    TIRAGN_WEBSOCKET_ENDPOINT_URL="",
    # backend/.env points these at the local Docker stand-ins; tests use moto (in memory) instead
    TIRAGN_S3_ENDPOINT_URL="",
    TIRAGN_S3_PUBLIC_ENDPOINT_URL="",
    TIRAGN_SQS_ENDPOINT_URL="",
    AWS_DEFAULT_REGION="eu-north-1",
    AWS_ACCESS_KEY_ID="testing",
    AWS_SECRET_ACCESS_KEY="testing",  # noqa: S105 - moto dummy
)
for k in ("AWS_PROFILE", "AWS_SESSION_TOKEN"):
    os.environ.pop(k, None)

import jwt  # noqa: E402
import psycopg  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

MIGRATIONS = Path(__file__).resolve().parents[2] / "frontend" / "migrations"
KEEP = {"report_templates"}  # seeded by migrations and not changed by tests

BOOTSTRAP = """
do $$ begin create role anon nologin; exception when duplicate_object then null; end $$;
do $$ begin create role authenticated nologin; exception when duplicate_object then null; end $$;
create schema auth;
create table auth."user" (
  id text primary key, name text not null default '', email text not null,
  "emailVerified" boolean not null default true, "createdAt" timestamptz not null default now()
);
create function auth.uid() returns text language sql stable
  as $f$ select nullif(current_setting('request.jwt.claim.sub', true), '') $f$;
grant usage on schema auth to anon, authenticated;
grant execute on function auth.uid() to anon, authenticated;
"""


def _admin_conn():
    return psycopg.connect(
        host=PG.hostname,
        port=PG.port,
        user=PG.username,
        password=PG.password,
        dbname="postgres",
        autocommit=True,
    )


@pytest.fixture(scope="session")
def engine():
    with _admin_conn() as c:
        c.execute("drop database if exists tiragn_test with (force)")
        c.execute("create database tiragn_test")
    url = f"postgresql+psycopg://{PG.username}:{PG.password}@{PG.hostname}:{PG.port}/tiragn_test"
    eng = create_engine(url, pool_size=10, max_overflow=10)
    with psycopg.connect(url.replace("+psycopg", ""), autocommit=True) as c:
        c.execute(BOOTSTRAP)
        for f in sorted(MIGRATIONS.glob("*.sql")):
            c.execute(f.read_text())
    from app import db

    db.set_engine(eng)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def clean(engine):
    yield
    with engine.begin() as c:
        tables = [
            r[0] for r in c.execute(text("select tablename from pg_tables where schemaname = 'public'"))
        ]
        wipe = ", ".join(f"public.{t}" for t in tables if t not in KEEP)
        # Replica role skips the append-only audit triggers so tests can start clean.
        c.execute(text("set local session_replication_role = replica"))
        c.execute(text(f'truncate {wipe}, auth."user" restart identity cascade'))


# --------------------------------------------------------------------------- AWS mocks


@pytest.fixture(autouse=True)
def aws():
    from moto import mock_aws

    from app.services import storage

    with mock_aws():
        for fn in ("s3", "_s3", "client"):
            cached = getattr(storage, fn, None)
            if hasattr(cached, "cache_clear"):
                cached.cache_clear()
        import boto3

        boto3.client("s3", region_name="eu-north-1").create_bucket(
            Bucket="tiragn-test", CreateBucketConfiguration={"LocationConstraint": "eu-north-1"}
        )
        yield


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    """Capture queue messages instead of sending them to SQS."""
    from app.services import queue

    box: list[tuple[str, dict]] = []
    monkeypatch.setattr(queue, "send", lambda url, msg: box.append((url, msg)))
    return box


# --------------------------------------------------------------------------- sign-in


_KEY = ec.generate_private_key(ec.SECP256R1())


class _FakeJwks:
    class _K:
        key = _KEY.public_key()

    def get_signing_key_from_jwt(self, _token):
        return self._K()


@pytest.fixture(autouse=True)
def fake_jwks(monkeypatch):
    from app import auth

    monkeypatch.setattr(auth, "_jwks_client", lambda *_a, **_k: _FakeJwks())


def token(sub: str, email: str, *, verified: bool = True, exp_in: int = 900) -> str:
    now = int(time.time())
    claims = {
        "sub": sub,
        "email": email,
        "email_verified": verified,
        "name": "Test",
        "role": "user",
        "sid": "s",
        "iat": now,
        "exp": now + exp_in,
        "iss": "http://auth.test",
        "aud": "http://auth.test",
    }
    return jwt.encode(claims, _KEY, algorithm="ES256")


@pytest.fixture
def client(engine):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app, raise_server_exceptions=False)


class Actor:
    def __init__(self, user_id: uuid.UUID, sub: str, email: str, role: str):
        self.id, self.sub, self.email, self.role = user_id, sub, email, role
        self.headers = {"authorization": f"Bearer {token(sub, email)}"}


@pytest.fixture
def make_user(engine):
    """Create sign-in + profile rows directly. Radiologists are approved with a valid license
    and a schedule that covers every hour, unless told otherwise."""

    def _make(
        role: str = "patient",
        *,
        country: str = "ET",
        approved: bool = True,
        modalities=(),
        on_duty: bool = True,
        phone: str | None = "+251911000000",
        tz: str = "Africa/Addis_Ababa",
    ) -> Actor:
        sub = f"auth-{uuid.uuid4().hex[:12]}"
        email = f"{sub}@example.test"
        with engine.begin() as c:
            c.execute(text('insert into auth."user"(id, email) values (:s, :e)'), {"s": sub, "e": email})
            uid = c.execute(
                text(
                    "insert into public.users(auth_user_id, email, full_name, role, phone, timezone) "
                    "values (:s, :e, :n, :r, :p, :tz) returning id"
                ),
                {"s": sub, "e": email, "n": f"{role.title()} {sub[-4:]}", "r": role, "p": phone, "tz": tz},
            ).scalar_one()
            if role == "radiologist":
                c.execute(
                    text(
                        "insert into public.radiologist_profiles(user_id, country, modalities, verification_status, "
                        "available_now) values (:u, :c, :m, :v, :a)"
                    ),
                    {
                        "u": uid,
                        "c": country,
                        "m": list(modalities),
                        "v": "approved" if approved else "pending",
                        "a": True if on_duty else False,
                    },
                )
                c.execute(
                    text(
                        "insert into public.licenses(radiologist_id, license_number, issuing_authority, country, "
                        "expires_on, verified_at) values (:u, 'LIC-1', 'Board', :c, :d, "
                        "case when :v then now() end)"
                    ),
                    {
                        "u": uid,
                        "c": country,
                        "d": datetime.now(UTC).date() + timedelta(days=365),
                        "v": approved,
                    },
                )
                c.execute(
                    text(
                        "insert into public.licenses(radiologist_id, kind, verified_at) "
                        "values (:u, 'cv', case when :v then now() end)"
                    ),
                    {"u": uid, "v": approved},
                )
        return Actor(uid, sub, email, role)

    return _make


CASE = {
    "patient_name": "Demo Patient",
    "patient_sex": "F",
    "modality": "CR",
    "body_part": "CHEST",
    "clinical_history": "Cough for two weeks",
    "priority": "routine",
}


def put_object(key: str, body: bytes) -> None:
    import boto3

    boto3.client("s3", region_name="eu-north-1").put_object(Bucket="tiragn-test", Key=key, Body=body)


def upload_file(
    client,
    actor: Actor,
    case_id: str,
    body: bytes,
    *,
    kind: str = "image",
    name: str = "x.png",
    ctype: str = "image/png",
) -> dict:
    """Start, upload all parts (as the browser would, straight to S3), complete."""
    import boto3

    r = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        headers=actor.headers,
        json={"file_name": name, "content_type": ctype, "size_bytes": len(body), "kind": kind},
    )
    assert r.status_code == 201, r.text
    start = r.json()
    from app import db as dbm
    from app.models import CaseFile

    with dbm.session_scope() as s:
        key = s.get(CaseFile, uuid.UUID(start["file_id"])).s3_key
    boto3.client("s3", region_name="eu-north-1").upload_part(
        Bucket="tiragn-test", Key=key, UploadId=start["upload_id"], PartNumber=1, Body=body
    )
    r = client.post(f"/api/v1/cases/{case_id}/uploads/{start['file_id']}/complete", headers=actor.headers)
    assert r.status_code == 200, r.text
    return r.json()


PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


def queued_case(client, submitter: Actor, **over) -> dict:
    r = client.post("/api/v1/cases", headers=submitter.headers, json={**CASE, **over})
    assert r.status_code == 201, r.text
    case = r.json()
    upload_file(client, submitter, case["id"], PNG)
    r = client.post(f"/api/v1/cases/{case['id']}/submit", headers=submitter.headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "queued"
    return r.json()


def utc(**kw) -> datetime:
    return datetime.now(UTC) + timedelta(**kw)
