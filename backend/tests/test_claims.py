"""Atomic claims, release, claim expiry, escalation and timers.
AC-03, AC-04, AC-07; FR-CLM-01..05, FR-SHF-04, FR-VER-04."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta

from conftest import queued_case
from sqlalchemy import text

from app.db import session_scope
from app.errors import ApiError
from app.models import User
from app.services import cases as svc
from jobs import timers


def test_concurrent_claims_have_one_winner(client, make_user):
    """AC-03: 10 radiologists click Claim at the same instant; exactly one wins."""
    patient = make_user("patient")
    rads = [make_user("radiologist") for _ in range(10)]
    case = queued_case(client, patient, priority="emergency")
    barrier = threading.Barrier(len(rads))
    results: list[str] = []
    lock = threading.Lock()

    def attempt(rad):
        barrier.wait()
        try:
            with session_scope() as db:
                svc.claim(db, uuid.UUID(case["id"]), db.get(User, rad.id))
            outcome = "won"
        except ApiError as exc:
            outcome = exc.code
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt, args=(r,)) for r in rads]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("won") == 1
    assert results.count("case_already_claimed") == 9


def test_second_claim_via_api_is_409(client, make_user):
    patient, a, b = make_user("patient"), make_user("radiologist"), make_user("radiologist")
    case = queued_case(client, patient)
    assert client.post(f"/api/v1/cases/{case['id']}/claim", headers=a.headers).status_code == 201
    r = client.post(f"/api/v1/cases/{case['id']}/claim", headers=b.headers)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "case_already_claimed"
    # Claimed case leaves everyone's queue (FR-CLM-02).
    assert client.get("/api/v1/queue", headers=b.headers).json()["cases"] == []


def test_unapproved_radiologist_has_no_queue(client, make_user):
    pending = make_user("radiologist", approved=False)
    r = client.get("/api/v1/queue", headers=pending.headers)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "radiologist_not_approved"


def test_modality_matching(client, make_user):
    patient = make_user("patient")
    ct_only = make_user("radiologist", modalities=["CT"])
    case = queued_case(client, patient)  # CR
    assert client.get("/api/v1/queue", headers=ct_only.headers).json()["cases"] == []
    r = client.post(f"/api/v1/cases/{case['id']}/claim", headers=ct_only.headers)
    assert r.json()["error"]["code"] == "not_eligible"
    dx = make_user("radiologist", modalities=["DX"])  # CR and DX are one family
    assert len(client.get("/api/v1/queue", headers=dx.headers).json()["cases"]) == 1


def test_queue_order_emergency_first(client, make_user):
    patient, rad = make_user("patient"), make_user("radiologist")
    routine = queued_case(client, patient, priority="routine")
    emergency = queued_case(client, patient, priority="emergency")
    urgent = queued_case(client, patient, priority="urgent")
    ids = [c["id"] for c in client.get("/api/v1/queue", headers=rad.headers).json()["cases"]]
    assert ids == [emergency["id"], urgent["id"], routine["id"]]


def test_one_case_at_a_time(client, make_user, engine):
    """FR-CLM-05: a radiologist finishes (or releases) the current case before taking another."""
    patient, rad = make_user("patient"), make_user("radiologist")
    first, second = queued_case(client, patient), queued_case(client, patient)
    assert client.post(f"/api/v1/cases/{first['id']}/claim", headers=rad.headers).status_code == 201
    r = client.post(f"/api/v1/cases/{second['id']}/claim", headers=rad.headers)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "claim_limit"
    assert r.json()["error"]["details"] == {"case_id": first["id"]}
    assert len(client.get("/api/v1/me/claims", headers=rad.headers).json()) == 1
    # The second case is still in the queue for everyone else.
    assert second["id"] in [c["id"] for c in client.get("/api/v1/queue", headers=rad.headers).json()["cases"]]
    # Releasing the first case frees the radiologist to take another.
    rel = client.post(
        f"/api/v1/cases/{first['id']}/release", headers=rad.headers, json={"reason": "Not my area"}
    )
    assert rel.status_code == 200, rel.text
    assert client.post(f"/api/v1/cases/{second['id']}/claim", headers=rad.headers).status_code == 201


def test_release_returns_case_to_queue(client, make_user):
    patient, rad, other = make_user("patient"), make_user("radiologist"), make_user("radiologist")
    case = queued_case(client, patient)
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers)
    assert (
        client.post(
            f"/api/v1/cases/{case['id']}/release", headers=other.headers, json={"reason": "not mine"}
        ).status_code
        == 403
    )
    r = client.post(
        f"/api/v1/cases/{case['id']}/release", headers=rad.headers, json={"reason": "outside expertise"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "queued"
    assert client.post(f"/api/v1/cases/{case['id']}/claim", headers=other.headers).status_code == 201


def test_claim_expiry(client, make_user, engine):
    """AC-04: an untouched claim returns to the queue when its timer fires."""
    patient, rad = make_user("patient"), make_user("radiologist")
    case = queued_case(client, patient)
    claim = client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).json()
    # Too early: nothing happens.
    assert timers.handler({"timer": "claim", "claim_id": claim["id"]}, None) == {"expired": False}
    with engine.begin() as c:
        c.execute(
            text("update claims set expires_at = now() - interval '1 minute' where id = :i"),
            {"i": claim["id"]},
        )
    assert timers.handler({"timer": "claim", "claim_id": claim["id"]}, None) == {"expired": True}
    assert timers.handler({"timer": "claim", "claim_id": claim["id"]}, None) == {
        "expired": False
    }  # idempotent
    assert client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()["status"] == "queued"


def test_saved_draft_prevents_expiry(client, make_user, engine):
    patient, rad = make_user("patient"), make_user("radiologist")
    case = queued_case(client, patient)
    claim = client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).json()
    client.post(f"/api/v1/cases/{case['id']}/report", headers=rad.headers, json={})
    with engine.begin() as c:
        c.execute(
            text("update claims set expires_at = now() - interval '1 minute' where id = :i"),
            {"i": claim["id"]},
        )
    assert timers.handler({"timer": "claim", "claim_id": claim["id"]}, None) == {"expired": False}


def test_released_draft_is_taken_over(client, make_user):
    patient, a, b = make_user("patient"), make_user("radiologist"), make_user("radiologist")
    case = queued_case(client, patient)
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=a.headers)
    first = client.post(f"/api/v1/cases/{case['id']}/report", headers=a.headers, json={}).json()
    client.post(f"/api/v1/cases/{case['id']}/release", headers=a.headers, json={"reason": "shift over"})
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=b.headers)
    r = client.post(f"/api/v1/cases/{case['id']}/report", headers=b.headers, json={})
    assert r.status_code == 201
    assert r.json()["id"] == first["id"]
    assert (
        client.put(f"/api/v1/reports/{first['id']}", headers=a.headers, json={"sections": {}}).status_code
        == 403
    )


def test_emergency_escalates_once_at_threshold(client, make_user, engine):
    """AC-07: unclaimed emergency case escalates after 10 minutes to on-duty radiologists and admins."""
    patient = make_user("patient")
    on = make_user("radiologist", country="US")
    off = make_user("radiologist", on_duty=False)
    admin = make_user("admin")
    case = queued_case(client, patient, priority="emergency")
    assert timers.handler({"timer": "escalation", "case_id": case["id"]}, None) == {"escalated": False}
    with engine.begin() as c:
        c.execute(
            text("update cases set queued_at = now() - interval '11 minutes' where id = :i"),
            {"i": case["id"]},
        )
    assert timers.handler({"timer": "escalation", "case_id": case["id"]}, None) == {"escalated": True}
    assert timers.handler({"timer": "escalation", "case_id": case["id"]}, None) == {"escalated": False}
    with engine.connect() as c:
        notified = set(c.execute(text("select notified_user_ids from escalations")).scalar_one())
        types = (
            c.execute(text("select distinct user_id from notifications where type = 'case.escalated'"))
            .scalars()
            .all()
        )
    assert {on.id, admin.id} <= {uuid.UUID(str(u)) for u in notified}
    assert off.id not in {uuid.UUID(str(u)) for u in notified}
    assert set(types) >= {on.id, admin.id}


def test_routine_never_escalates_and_sweep(client, make_user, engine):
    patient = make_user("patient")
    make_user("radiologist")
    routine = queued_case(client, patient, priority="routine")
    urgent = queued_case(client, patient, priority="urgent")
    with engine.begin() as c:
        c.execute(text("update cases set queued_at = now() - interval '2 hours'"))
    quiet = {"ingest_resent": 0, "pdf_resent": 0, "notifications_resent": 0, "tour_refreshed": False}
    assert timers.handler({"timer": "sweep"}, None) == {"claims_expired": 0, "escalated": 1, **quiet}
    assert timers.handler({}, None) == {"claims_expired": 0, "escalated": 0, **quiet}
    with engine.connect() as c:
        assert c.execute(text("select case_id from escalations")).scalar_one() == uuid.UUID(urgent["id"])
    assert routine["id"] != urgent["id"]


def test_license_check_suspends_and_warns(make_user, engine):
    expired = make_user("radiologist")
    soon = make_user("radiologist")
    with engine.begin() as c:
        c.execute(
            text("update licenses set expires_on = :d where radiologist_id = :i"),
            {"d": datetime.now(UTC).date() - timedelta(days=1), "i": expired.id},
        )
        c.execute(
            text("update licenses set expires_on = :d where radiologist_id = :i"),
            {"d": datetime.now(UTC).date() + timedelta(days=10), "i": soon.id},
        )
    assert timers.handler({"timer": "license_check"}, None) == {"expired": 1, "warned": 1}
    assert timers.handler({"timer": "license_check"}, None) == {"expired": 0, "warned": 0}
    with engine.connect() as c:
        assert (
            c.execute(
                text("select verification_status from radiologist_profiles where user_id = :i"),
                {"i": expired.id},
            ).scalar_one()
            == "expired"
        )


def test_eventbridge_schedules(client, make_user, monkeypatch):
    """With the EventBridge backend, queueing arms an at() schedule and claiming swaps it."""
    import boto3

    from app.config import get_settings
    from app.services import scheduler

    s = get_settings()
    monkeypatch.setattr(s, "scheduler_backend", "eventbridge")
    monkeypatch.setattr(s, "scheduler_group", "default")
    monkeypatch.setattr(s, "scheduler_target_arn", "arn:aws:lambda:eu-north-1:123456789012:function:timers")
    monkeypatch.setattr(s, "scheduler_role_arn", "arn:aws:iam::123456789012:role/scheduler")
    scheduler._client.cache_clear()
    patient, rad = make_user("patient"), make_user("radiologist")
    case = queued_case(client, patient, priority="emergency")
    sch = boto3.client("scheduler", region_name="eu-north-1")
    names = [x["Name"] for x in sch.list_schedules()["Schedules"]]
    assert names == [f"escalation-{case['id']}"]
    got = sch.get_schedule(Name=names[0], GroupName="default")
    assert got["ScheduleExpression"].startswith("at(")
    assert json.loads(got["Target"]["Input"])["timer"] == "escalation"
    claim = client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).json()
    names = [x["Name"] for x in sch.list_schedules()["Schedules"]]
    assert names == [f"claim-{claim['id']}"]
    scheduler._client.cache_clear()
