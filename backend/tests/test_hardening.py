"""Review fixes: work leaves only after commit, lost work is re-sent, uploads cannot exceed what
was declared, suspension releases claims, two-factor and license checks run on the server."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import boto3
from conftest import CASE, PNG, queued_case
from sqlalchemy import text

from app import db as dbm
from app.models import Case
from app.services import queue, signin_admin
from jobs import timers


def test_queue_message_waits_for_commit(sent):
    """A worker must never see the rows as they were before the change (PDF, ingest, notify)."""
    with dbm.session_scope() as db:
        queue.enqueue_pdf(db, "report", "r1")
        assert sent == []  # not yet: the transaction is still open
    assert sent == [("", {"kind": "report", "report_id": "r1", "addendum_id": None})]


def test_queue_message_dropped_on_rollback(sent):
    try:
        with dbm.session_scope() as db:
            queue.enqueue_ingest(db, "c1")
            raise RuntimeError("request failed")
    except RuntimeError:
        pass
    assert sent == []


def test_sweep_resends_stuck_ingest(client, make_user, engine, sent):
    from conftest import upload_file

    patient = make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    dcm = b"\0" * 128 + b"DICM" + b"\0" * 16
    upload_file(client, patient, cid, dcm, kind="dicom_upload", name="a.dcm", ctype="application/dicom")
    assert client.post(f"/api/v1/cases/{cid}/submit", headers=patient.headers).json()["status"] == "submitted"
    sent.clear()  # as if the send after commit had failed
    assert timers.handler({"timer": "sweep"}, None)["ingest_resent"] == 0  # too soon to tell
    with engine.begin() as c:
        c.execute(
            text("update cases set submitted_at = now() - interval '6 minutes' where id = :i"), {"i": cid}
        )
    assert timers.handler({"timer": "sweep"}, None)["ingest_resent"] == 1
    assert ("", {"kind": "ingest", "case_id": cid}) in sent


def test_upload_larger_than_declared_is_rejected(client, make_user):
    """Presigned parts cannot cap their size, so completion checks it (FR-SEC-09)."""
    patient = make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    start = client.post(
        f"/api/v1/cases/{cid}/uploads",
        headers=patient.headers,
        json={"file_name": "x.png", "content_type": "image/png", "size_bytes": 10, "kind": "image"},
    ).json()
    with dbm.session_scope() as s:
        from app.models import CaseFile

        key = s.get(CaseFile, uuid.UUID(start["file_id"])).s3_key
    boto3.client("s3", region_name="eu-north-1").upload_part(
        Bucket="tiragn-test", Key=key, UploadId=start["upload_id"], PartNumber=1, Body=PNG * 10
    )
    out = client.post(
        f"/api/v1/cases/{cid}/uploads/{start['file_id']}/complete", headers=patient.headers
    ).json()
    assert out["status"] == "rejected"
    assert "larger than the size declared" in out["rejection_reason"]


def test_suspending_a_radiologist_releases_claims_and_bans(client, make_user, monkeypatch):
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(signin_admin, "ban", lambda sub, reason: calls.append(("ban", sub)) or True)
    monkeypatch.setattr(signin_admin, "unban", lambda sub: calls.append(("unban", sub)) or True)
    patient, rad, admin = make_user("patient"), make_user("radiologist"), make_user("admin")
    case = queued_case(client, patient)
    assert client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).status_code == 201
    r = client.post(
        f"/api/v1/admin/users/{rad.id}/suspend", headers=admin.headers, json={"reason": "license query"}
    )
    assert r.status_code == 200, r.text
    assert calls == [("ban", rad.sub)]
    assert client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()["status"] == "queued"
    assert client.get("/api/v1/queue", headers=rad.headers).json()["error"]["code"] == "account_suspended"
    r = client.post(
        f"/api/v1/admin/users/{rad.id}/reactivate", headers=admin.headers, json={"reason": "cleared"}
    )
    assert r.status_code == 200
    assert calls[-1] == ("unban", rad.sub)


def test_two_factor_is_optional(client, make_user, monkeypatch):
    """FR-AUTH-05: two-factor sign-in is optional; a radiologist or admin without it can work."""
    monkeypatch.setattr(signin_admin, "two_factor_enabled", lambda sub: False)
    rad, admin = make_user("radiologist"), make_user("admin")
    assert client.get("/api/v1/queue", headers=rad.headers).status_code == 200
    assert client.get("/api/v1/admin/radiologists", headers=admin.headers).status_code == 200


def test_expired_license_closes_the_queue_at_once(client, make_user, engine):
    rad = make_user("radiologist")
    with engine.begin() as c:
        c.execute(
            text("update licenses set expires_on = :d where radiologist_id = :u"),
            {"d": datetime.now(UTC).date() - timedelta(days=1), "u": rad.id},
        )
    assert client.get("/api/v1/queue", headers=rad.headers).json()["error"]["code"] == "license_expired"


def test_csv_export_quotes_formulas(client, make_user, engine):
    patient, admin = make_user("patient"), make_user("admin")
    case = queued_case(client, patient, body_part='=HYPERLINK("x")')
    with dbm.session_scope() as s:
        assert s.get(Case, uuid.UUID(case["id"])) is not None
    body = client.get("/api/v1/admin/export/cases.csv", headers=admin.headers).text
    assert "'=HYPERLINK" in body


def test_client_ip_ignores_spoofed_forwarded_for():
    from starlette.requests import Request

    from app.auth import client_ip

    def req(client_host: str, xff: str | None) -> Request:
        headers = [(b"x-forwarded-for", xff.encode())] if xff else []
        return Request({"type": "http", "headers": headers, "client": (client_host, 0)})

    assert client_ip(req("203.0.113.9", "6.6.6.6")) == "203.0.113.9"  # API Gateway sourceIp
    assert client_ip(req("127.0.0.1", "6.6.6.6, 198.51.100.4")) == "198.51.100.4"  # behind the adapter


def test_daily_upload_limit_per_person(client, make_user, engine):
    """FR-SEC-09: at most 1 GB per person in any 24 hours, across all their cases."""
    patient = make_user("patient")
    mb = 1024**2

    def start(cid, size):
        return client.post(
            f"/api/v1/cases/{cid}/uploads",
            headers=patient.headers,
            json={
                "file_name": "a.dcm",
                "content_type": "application/dicom",
                "size_bytes": size,
                "kind": "dicom_upload",
            },
        )

    one = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    two = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    assert start(one, 2048 * mb).json()["error"]["code"] == "daily_upload_limit"  # bigger than a day
    assert start(one, 600 * mb).status_code == 201
    refused = start(two, 500 * mb)  # another case, same person
    assert refused.status_code == 400
    err = refused.json()["error"]
    assert err["code"] == "daily_upload_limit" and "424 MB left" in err["message"]
    assert err["details"]["used_bytes"] == 600 * mb and err["details"]["retry_at"]
    assert start(two, 400 * mb).status_code == 201  # what is left still fits
    assert make_user("patient").headers  # someone else is not affected
    with engine.begin() as c:
        c.execute(text("update case_files set created_at = now() - interval '25 hours'"))
    assert start(two, 500 * mb).status_code == 201  # a day later
