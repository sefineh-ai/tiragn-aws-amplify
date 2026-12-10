"""Admin, coverage, metrics, messages, notifications, WebSocket.
FR-ADM-01..06, FR-VER-03, FR-SHF-01..06, FR-MSG, FR-NTF-04/05, FR-AUD-03."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import queued_case, token, upload_file
from sqlalchemy import text


def test_radiologist_onboarding_and_approval(client, make_user, engine):
    """FR-VER-01..03: profile, license with a presigned upload, admin approval, queue access."""
    rad = make_user("radiologist", approved=False)
    admin = make_user("admin")
    r = client.put(
        "/api/v1/radiologists/me/profile",
        headers=rad.headers,
        json={"country": "US", "modalities": ["CT", "CR"], "subspecialties": ["neuro"]},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/v1/radiologists/me/licenses",
        headers=rad.headers,
        json={
            "license_number": "NY-1",
            "issuing_authority": "NYSED",
            "country": "US",
            "expires_on": (datetime.now(UTC).date() + timedelta(days=400)).isoformat(),
            "file_name": "lic.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1000,
        },
    )
    assert r.status_code == 201, r.text
    assert "X-Amz-Expires=900" in r.json()["upload_url"]
    # Approval needs the scan itself, not only the typed details.
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/approve", headers=admin.headers, json={"reason": "checked"}
    )
    assert r.json()["error"]["code"] == "no_valid_license"
    put_license_scan(engine, rad.id)
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/approve", headers=admin.headers, json={"reason": "checked"}
    )
    assert r.json()["error"]["code"] == "cv_required"
    # The fixture's CV row has no scan; the radiologist uploads one.
    r = client.post(
        "/api/v1/radiologists/me/licenses",
        headers=rad.headers,
        json={"kind": "cv", "file_name": "cv.pdf", "content_type": "application/pdf", "size_bytes": 500},
    )
    assert r.status_code == 201, r.text
    put_license_scan(engine, rad.id)
    assert len(client.get("/api/v1/radiologists/me/licenses", headers=rad.headers).json()) == 4

    pending = client.get("/api/v1/admin/radiologists?status=pending", headers=admin.headers).json()
    assert [p["user_id"] for p in pending] == [str(rad.id)]
    assert client.get("/api/v1/admin/radiologists", headers=rad.headers).status_code == 403
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/approve", headers=admin.headers, json={"reason": "checked"}
    )
    assert r.json()["verification_status"] == "approved"
    assert client.get("/api/v1/queue", headers=rad.headers).status_code == 200
    me = client.get("/api/v1/me", headers=rad.headers).json()
    assert me["radiologist"]["verification_status"] == "approved"
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/reject", headers=admin.headers, json={"reason": "expired"}
    )
    # An approved radiologist with a verified license is suspended, not rejected; only a new
    # license waiting for review can be declined.
    assert r.json()["error"]["code"] == "nothing_to_decline"


def put_license_scan(engine, user_id) -> None:
    """Stand in for the browser's presigned PUT of every license scan this person has."""
    import boto3

    with engine.connect() as c:
        keys = c.execute(
            text(
                "select document_s3_key from licenses where radiologist_id = :u and document_s3_key is not null"
            ),
            {"u": user_id},
        ).scalars()
        for key in keys:
            boto3.client("s3", region_name="eu-north-1").put_object(
                Bucket="tiragn-test", Key=key, Body=b"%PDF-1.4"
            )


def test_renewed_license_waits_for_an_administrator(client, make_user, engine):
    """FR-VER-04: a radiologist cannot restore or extend their own access by adding a license."""
    rad, admin = make_user("radiologist"), make_user("admin")
    with engine.begin() as c:
        c.execute(
            text("update licenses set expires_on = :d"), {"d": datetime.now(UTC).date() - timedelta(days=1)}
        )
    assert client.get("/api/v1/queue", headers=rad.headers).json()["error"]["code"] == "license_expired"
    r = client.post(
        "/api/v1/radiologists/me/licenses",
        headers=rad.headers,
        json={
            "license_number": "FAKE-9",
            "issuing_authority": "Anyone",
            "country": "US",
            "expires_on": (datetime.now(UTC).date() + timedelta(days=3650)).isoformat(),
            "file_name": "lic.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1000,
        },
    )
    assert r.status_code == 201, r.text
    put_license_scan(engine, rad.id)
    # Still no queue: the new license has not been checked.
    assert client.get("/api/v1/queue", headers=rad.headers).json()["error"]["code"] == "license_pending"
    review = client.get("/api/v1/admin/radiologists?status=pending", headers=admin.headers).json()
    row = next(x for x in review if x["user_id"] == str(rad.id))
    assert row["needs_review"] is True
    assert [lic["verified"] for lic in row["licenses"] if lic["license_number"] == "FAKE-9"] == [False]
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/approve",
        headers=admin.headers,
        json={"reason": "renewal checked"},
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/queue", headers=rad.headers).status_code == 200
    assert not [
        x
        for x in client.get("/api/v1/admin/radiologists?status=pending", headers=admin.headers).json()
        if x["user_id"] == str(rad.id)
    ]


def test_approve_needs_valid_license(client, make_user, engine):
    rad, admin = make_user("radiologist", approved=False), make_user("admin")
    with engine.begin() as c:
        c.execute(
            text("update licenses set expires_on = :d"), {"d": datetime.now(UTC).date() - timedelta(days=1)}
        )
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/approve",
        headers=admin.headers,
        json={"reason": "license checked"},
    )
    assert r.json()["error"]["code"] == "no_valid_license"


def test_availability_and_coverage_bar(client, make_user):
    """FR-SHF-06: Ethiopia by day, the United States overnight (Ethiopian time)."""
    et = make_user("radiologist", country="ET")
    us = make_user("radiologist", country="US")
    admin = make_user("admin")
    week = range(7)
    r = client.put(
        "/api/v1/radiologists/me/availability",
        headers=et.headers,
        json={
            "timezone": "Africa/Addis_Ababa",
            "windows": [{"weekday": d, "start_local": "08:00", "end_local": "17:00"} for d in week],
        },
    )
    assert r.status_code == 200, r.text
    # New York 16:00-02:00 (crosses midnight) = Addis 00:00-10:00 in December.
    r = client.put(
        "/api/v1/radiologists/me/availability",
        headers=us.headers,
        json={
            "timezone": "America/New_York",
            "windows": [{"weekday": d, "start_local": "16:00", "end_local": "02:00"} for d in week],
            "unavailable": [{"date_from": "2026-12-25", "date_to": "2026-12-26"}],
        },
    )
    assert r.json()["windows"][0] == {"weekday": 0, "start_local": "16:00", "end_local": "02:00"}
    hours = client.get("/api/v1/admin/coverage?day=2026-12-09", headers=admin.headers).json()["hours"]
    assert hours[2]["by_country"] == {"ET": 0, "US": 1}
    assert hours[9]["by_country"] == {"ET": 1, "US": 1}
    assert hours[12]["by_country"] == {"ET": 1, "US": 0}
    assert hours[20]["uncovered"] is True
    # Unavailable dates are local to the radiologist: 26 Dec 02:30 Addis = 25 Dec 18:30 New York.
    xmas = client.get("/api/v1/admin/coverage?day=2026-12-26", headers=admin.headers).json()["hours"]
    assert xmas[2]["by_country"]["US"] == 0
    r = client.post("/api/v1/radiologists/me/available-now", headers=us.headers, json={"available": False})
    assert r.json()["available_now"] is False


def test_bad_timezone_rejected(client, make_user):
    rad = make_user("radiologist")
    r = client.put(
        "/api/v1/radiologists/me/availability",
        headers=rad.headers,
        json={"timezone": "Mars/Olympus", "windows": []},
    )
    assert r.status_code == 422


def test_metrics_day_vs_night(client, make_user, engine):
    """Impact: turnaround by priority and by hour of day, day vs night in Ethiopian time."""
    patient, admin = make_user("patient"), make_user("admin")
    rad = make_user("radiologist", country="US")
    day = queued_case(client, patient, priority="routine")
    night = queued_case(client, patient, priority="emergency")
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    with engine.begin() as c:
        # Day: 10:00 Addis (07:00 UTC), 60 minutes. Night: 02:00 Addis (23:00 UTC), 30 minutes.
        for cid, ts, minutes in (
            (day["id"], f"{yesterday} 07:00+00", 60),
            (night["id"], f"{yesterday} 23:00+00", 30),
        ):
            c.execute(
                text(
                    "update cases set status = 'reported', submitted_at = cast(:ts as timestamptz), "
                    "reported_at = cast(:ts as timestamptz) + make_interval(mins => :m) where id = :i"
                ),
                {"ts": ts, "m": minutes, "i": cid},
            )
            c.execute(
                text(
                    "insert into reports(case_id, radiologist_id, sections, status, signed_at, content_sha256) "
                    "values (:i, :r, '{}', 'signed', now(), 'x')"
                ),
                {"i": cid, "r": rad.id},
            )
    m = client.get(
        f"/api/v1/admin/metrics?start={yesterday - timedelta(days=1)}", headers=admin.headers
    ).json()
    tat = m["turnaround"]
    assert tat["overall"]["count"] == 2
    assert tat["by_priority"]["emergency"]["median_minutes"] == 30
    assert tat["by_priority"]["urgent"]["count"] == 0
    assert tat["day_vs_night"]["night"]["median_minutes"] == 30
    assert tat["day_vs_night"]["day"]["median_minutes"] == 60
    # both within their priority's target (emergency 60 min, routine 24 h by default)
    assert tat["day_vs_night"]["night"]["within_target"] == 1
    assert tat["day_vs_night"]["day"]["within_target"] == 1
    assert tat["by_hour_of_submission"][2]["count"] == 1
    assert tat["by_hour_of_submission"][10]["count"] == 1
    assert m["cases_per_radiologist"][0]["reports"] == 2
    assert len(m["coverage"]["hours"]) == 24
    r = client.get(
        f"/api/v1/admin/export/cases.csv?start={yesterday - timedelta(days=1)}", headers=admin.headers
    )
    assert r.status_code == 200
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("case_number,priority")
    assert len(lines) == 3
    assert "Demo Patient" not in r.text  # export carries no patient identity
    assert (
        client.get("/api/v1/admin/metrics?start=2020-01-01&end=2026-01-01", headers=admin.headers).json()[
            "error"
        ]["code"]
        == "bad_range"
    )


def test_settings(client, make_user):
    admin = make_user("admin")
    s = client.get("/api/v1/admin/settings", headers=admin.headers).json()
    assert s["escalation_after_minutes"]["emergency"] == 10
    r = client.put(
        "/api/v1/admin/settings",
        headers=admin.headers,
        json={
            "values": {
                "escalation_after_minutes": {"emergency": 5, "urgent": 30},
                "message_thread_open_days": 14,
            }
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["escalation_after_minutes"]["emergency"] == 5
    for bad in (
        {"message_thread_open_days": 0},
        {"max_open_claims": 2},
        {"nope": 1},
        {"deidentify_on_ingest": "yes"},
        {"claim_timeout_minutes": {"emergency": "soon"}},
        {"facility": {"x": 1}},
    ):
        assert (
            client.put("/api/v1/admin/settings", headers=admin.headers, json={"values": bad}).status_code
            == 400
        )


def test_users_suspend_promote_audit(client, make_user):
    admin, patient, physician = make_user("admin"), make_user("patient"), make_user("physician")
    users = client.get("/api/v1/admin/users?role=patient", headers=admin.headers).json()
    assert [u["id"] for u in users] == [str(patient.id)]
    assert (
        client.post(
            f"/api/v1/admin/users/{admin.id}/suspend", headers=admin.headers, json={"reason": "self test"}
        ).status_code
        == 409
    )
    r = client.post(
        f"/api/v1/admin/users/{patient.id}/suspend", headers=admin.headers, json={"reason": "abuse"}
    )
    assert r.json()["status"] == "suspended"
    assert client.get("/api/v1/me", headers=patient.headers).status_code == 403
    client.post(
        f"/api/v1/admin/users/{patient.id}/reactivate",
        headers=admin.headers,
        json={"reason": "license checked"},
    )
    assert client.get("/api/v1/me", headers=patient.headers).status_code == 200
    r = client.post(
        "/api/v1/admin/users",
        headers=admin.headers,
        json={"email": physician.email, "full_name": "Second Admin"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "admin"
    r = client.post(
        "/api/v1/admin/users", headers=admin.headers, json={"email": "ghost@x.test", "full_name": "G"}
    )
    assert r.json()["error"]["code"] == "user_not_found"
    log = client.get("/api/v1/admin/audit?action=admin.", headers=admin.headers).json()
    assert {e["action"] for e in log} >= {"admin.user_suspended", "admin.user_active", "admin.user_promoted"}


def test_reassign(client, make_user):
    patient, admin = make_user("patient"), make_user("admin")
    a, b = make_user("radiologist"), make_user("radiologist")
    case = queued_case(client, patient, priority="emergency")
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=a.headers)
    r = client.post(
        f"/api/v1/admin/cases/{case['id']}/reassign",
        headers=admin.headers,
        json={"radiologist_id": str(b.id), "reason": "a went off shift"},
    )
    assert r.status_code == 200, r.text
    assert client.get(f"/api/v1/cases/{case['id']}", headers=b.headers).status_code == 200
    assert client.get(f"/api/v1/cases/{case['id']}", headers=a.headers).status_code == 403
    r = client.post(
        f"/api/v1/admin/cases/{case['id']}/reassign",
        headers=admin.headers,
        json={"radiologist_id": str(patient.id), "reason": "wrong person"},
    )
    assert r.json()["error"]["code"] == "not_eligible"
    all_cases = client.get("/api/v1/cases?priority=emergency", headers=admin.headers).json()
    assert [c["id"] for c in all_cases] == [case["id"]]


def test_templates_admin(client, make_user):
    admin = make_user("admin")
    body = {
        "name": "MRI Knee",
        "modality": "MR",
        "body_part": "KNEE",
        "sections": [{"key": "findings", "label": "Findings", "default": ""}],
    }
    r = client.post("/api/v1/admin/report-templates", headers=admin.headers, json=body)
    assert r.status_code == 201, r.text
    assert client.post("/api/v1/admin/report-templates", headers=admin.headers, json=body).status_code == 409
    r = client.put(
        f"/api/v1/admin/report-templates/{r.json()['id']}",
        headers=admin.headers,
        json={**body, "active": False},
    )
    assert r.json()["active"] is False
    assert any(
        t["name"] == "MRI Knee"
        for t in client.get("/api/v1/admin/report-templates", headers=admin.headers).json()
    )


@pytest.fixture(autouse=True)
def _drop_test_templates(engine):
    yield
    with engine.begin() as c:
        c.execute(text("delete from report_templates where name = 'MRI Knee'"))


def test_messages(client, make_user, engine):
    """FR-MSG-01..03: submitter and radiologist talk on the case; others cannot; closes after 30 days."""
    patient, rad, stranger = make_user("patient"), make_user("radiologist"), make_user("patient")
    case = queued_case(client, patient)
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers)
    r = client.post(
        f"/api/v1/cases/{case['id']}/messages", headers=rad.headers, json={"body": "Any prior chest films?"}
    )
    assert r.status_code == 201, r.text
    assert r.json()["sender_role"] == "radiologist"
    client.post(f"/api/v1/cases/{case['id']}/messages", headers=patient.headers, json={"body": "No."})
    msgs = client.get(f"/api/v1/cases/{case['id']}/messages", headers=patient.headers).json()
    assert [m["body"] for m in msgs] == ["Any prior chest films?", "No."]
    assert client.get(f"/api/v1/cases/{case['id']}/messages", headers=stranger.headers).status_code == 403
    notes = client.get("/api/v1/notifications?unread=true", headers=patient.headers).json()
    assert any(n["type"] == "message.created" for n in notes)
    assert client.post("/api/v1/notifications/read", headers=patient.headers).json()["marked"] >= 1
    assert client.get("/api/v1/notifications?unread=true", headers=patient.headers).json() == []
    with engine.begin() as c:
        c.execute(
            text("update cases set reported_at = now() - interval '31 days' where id = :i"), {"i": case["id"]}
        )
    r = client.post(f"/api/v1/cases/{case['id']}/messages", headers=patient.headers, json={"body": "Thanks"})
    assert r.json()["error"]["code"] == "thread_closed"


def test_notification_preferences_and_delivery(client, make_user, engine, monkeypatch):
    from app.config import get_settings
    from app.db import session_scope
    from app.models import User
    from app.services import notify
    from jobs import notify as worker

    patient = make_user("patient")
    prefs = client.get("/api/v1/me/notification-preferences", headers=patient.headers).json()["preferences"]
    assert "sms" in prefs["report.ready"]
    r = client.put(
        "/api/v1/me/notification-preferences",
        headers=patient.headers,
        json={"preferences": {"report.ready": ["in_app"], "report.critical": ["in_app"]}},
    )
    assert r.status_code == 200, r.text
    assert (
        client.put(
            "/api/v1/me/notification-preferences",
            headers=patient.headers,
            json={"preferences": {"bogus": ["sms"]}},
        ).status_code
        == 422
    )
    with session_scope() as db:
        user = db.get(User, patient.id)
        assert notify.channels_for(db, user.id, "report.ready") == ["in_app"]
        assert "sms" in notify.channels_for(db, user.id, "report.critical")  # FR-NTF-03: cannot opt out
        notify.notify(db, user, "report.critical", "t", "b", dedupe="crit-1")
        notify.notify(db, user, "report.critical", "t", "b", dedupe="crit-1")  # deduplicated
    with engine.connect() as c:
        rows = c.execute(text("select id, channel, status from notifications order by channel")).all()
    assert [(r.channel, r.status) for r in rows] == [("in_app", "sent"), ("sms", "queued")]
    sms_id = next(r.id for r in rows if r.channel == "sms")
    worker.process({"notification_id": str(sms_id)})
    worker.process({"notification_id": str(sms_id)})  # idempotent
    with engine.connect() as c:
        assert (
            c.execute(text("select status from notifications where id = :i"), {"i": sms_id}).scalar_one()
            == "sent"
        )

    # A provider failure is recorded and raised so SQS retries, then dead-letters (FR-NTF-05).
    monkeypatch.setattr(get_settings(), "notify_backend", "aws")

    class Boom:
        def send_text_message(self, **_):
            raise RuntimeError("carrier rejected")

    monkeypatch.setattr(notify, "_sms", lambda: Boom())
    with session_scope() as db:
        notify.notify(db, db.get(User, patient.id), "report.critical", "t", "b", dedupe="crit-2")
    with engine.connect() as c:
        failing = c.execute(
            text("select id from notifications where channel = 'sms' and status = 'queued'")
        ).scalar_one()
    with pytest.raises(RuntimeError):
        worker.process({"notification_id": str(failing)})
    with engine.connect() as c:
        row = c.execute(text("select status, error from notifications where id = :i"), {"i": failing}).one()
    assert row.status == "failed"
    assert "carrier rejected" in row.error


def test_websocket_connect_disconnect(make_user, engine):
    from jobs import ws

    patient = make_user("patient")
    ev = {
        "requestContext": {"routeKey": "$connect", "connectionId": "c1"},
        "queryStringParameters": {"token": token(patient.sub, patient.email)},
    }
    assert ws.handler(ev, None) == {"statusCode": 200}
    assert ws.handler({**ev, "queryStringParameters": {"token": "bad"}}, None) == {"statusCode": 401}
    assert ws.handler({**ev, "queryStringParameters": {"token": token("nobody", "n@x.test")}}, None) == {
        "statusCode": 403
    }
    with engine.connect() as c:
        assert c.execute(text("select user_id from ws_connections")).scalar_one() == patient.id
    ws.handler({"requestContext": {"routeKey": "$disconnect", "connectionId": "c1"}}, None)
    with engine.connect() as c:
        assert c.execute(text("select count(*) from ws_connections")).scalar_one() == 0
    assert ws.handler({"requestContext": {}}, None) == {"statusCode": 400}


def test_audit_log_is_append_only(make_user, engine):
    import sqlalchemy.exc

    make_user("patient")
    with engine.begin() as c:
        c.execute(text("insert into audit_logs(action) values ('test.event')"))
    with pytest.raises(sqlalchemy.exc.DBAPIError), engine.begin() as c:
        c.execute(text("update audit_logs set action = 'tampered'"))
    with pytest.raises(sqlalchemy.exc.DBAPIError), engine.begin() as c:
        c.execute(text("delete from audit_logs"))


def test_signed_report_locked_in_database(client, make_user, engine):
    import sqlalchemy.exc

    patient, rad = make_user("patient"), make_user("radiologist")
    case = queued_case(client, patient)
    with engine.begin() as c:
        rid = c.execute(
            text(
                "insert into reports(case_id, radiologist_id, sections, status, signed_at, content_sha256) "
                "values (:c, :r, '{}', 'signed', now(), 'x') returning id"
            ),
            {"c": case["id"], "r": rad.id},
        ).scalar_one()
    with pytest.raises(sqlalchemy.exc.DBAPIError), engine.begin() as c:
        c.execute(text('update reports set sections = \'{"findings": "changed"}\' where id = :i'), {"i": rid})
    assert uuid.UUID(str(rid))


def test_message_attachment(client, make_user):
    """FR-MSG-02: the claiming radiologist attaches a file after submission; strangers cannot;
    the thread lists the file name and the patient can open it."""
    patient, rad, stranger = make_user("patient"), make_user("radiologist"), make_user("patient")
    case = queued_case(client, patient)
    cid = case["id"]
    big = {
        "file_name": "a.pdf",
        "content_type": "application/pdf",
        "size_bytes": 21 * 1024**2,
        "kind": "message_attachment",
    }
    assert (
        client.post(f"/api/v1/cases/{cid}/uploads", headers=patient.headers, json=big).json()["error"]["code"]
        == "attachment_too_large"
    )
    small = {**big, "size_bytes": 10}
    assert (
        client.post(f"/api/v1/cases/{cid}/uploads", headers=stranger.headers, json=small).status_code == 403
    )
    client.post(f"/api/v1/cases/{cid}/claim", headers=rad.headers)
    out = upload_file(
        client,
        rad,
        cid,
        b"%PDF-1.7" + b"\0" * 200,
        kind="message_attachment",
        name="prior-film.pdf",
        ctype="application/pdf",
    )
    assert out["status"] == "uploaded"
    r = client.post(
        f"/api/v1/cases/{cid}/messages",
        headers=rad.headers,
        json={"body": "See the attached note.", "attachment_file_id": out["file_id"]},
    )
    assert r.status_code == 201, r.text
    assert r.json()["attachment_name"] == "prior-film.pdf"
    msgs = client.get(f"/api/v1/cases/{cid}/messages", headers=patient.headers).json()
    assert msgs[-1]["attachment_mime"] == "application/pdf"
    url = client.get(f"/api/v1/cases/{cid}/files/{out['file_id']}/download", headers=patient.headers).json()[
        "url"
    ]
    assert "prior-film.pdf" in url


def _add_license(client, rad, number: str, days: int = 3650):
    return client.post(
        "/api/v1/radiologists/me/licenses",
        headers=rad.headers,
        json={
            "license_number": number,
            "issuing_authority": "Board",
            "country": "ET",
            "expires_on": (
                datetime.now(UTC).date() + timedelta(days=days)
            ).isoformat(),  # the server checks the UTC date
            "file_name": "lic.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1000,
        },
    )


def test_bad_renewal_is_declined_without_removing_access(client, make_user, engine):
    """FR-VER-04: declining one new license leaves access that rests on a verified one."""
    rad, admin = make_user("radiologist"), make_user("admin")
    assert _add_license(client, rad, "BAD-1").status_code == 201
    put_license_scan(engine, rad.id)
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/reject",
        headers=admin.headers,
        json={"reason": "scan unreadable"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["verification_status"] == "approved"
    assert client.get("/api/v1/queue", headers=rad.headers).status_code == 200
    pending = client.get("/api/v1/admin/radiologists?status=pending", headers=admin.headers).json()
    assert str(rad.id) not in [x["user_id"] for x in pending]
    mine = client.get("/api/v1/radiologists/me/licenses", headers=rad.headers).json()
    bad = next(x for x in mine if x["license_number"] == "BAD-1")
    assert bad["declined_at"] and bad["declined_reason"] == "scan unreadable" and not bad["verified_at"]
    # A later approval must not verify the declined license.
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/reject", headers=admin.headers, json={"reason": "second look"}
    )
    assert r.json()["error"]["code"] == "nothing_to_decline"
    with engine.connect() as c:
        assert (
            c.execute(text("select verified_at from licenses where license_number = 'BAD-1'")).scalar()
            is None
        )


def test_renewal_without_scan_says_so(client, make_user, engine):
    """The scan never reached S3: the radiologist is told, and admins are not asked to review it."""
    rad, admin = make_user("radiologist"), make_user("admin")
    with engine.begin() as c:
        c.execute(
            text("update licenses set expires_on = :d"), {"d": datetime.now(UTC).date() - timedelta(days=1)}
        )
    assert _add_license(client, rad, "NOSCAN-1").status_code == 201
    err = client.get("/api/v1/queue", headers=rad.headers).json()["error"]
    assert err["code"] == "license_document_missing"
    mine = client.get("/api/v1/radiologists/me/licenses", headers=rad.headers).json()
    assert next(x for x in mine if x["license_number"] == "NOSCAN-1")["has_document"] is False
    row = next(
        x
        for x in client.get("/api/v1/admin/radiologists", headers=admin.headers).json()
        if x["user_id"] == str(rad.id)
    )
    assert row["needs_review"] is False


def test_expired_license_cannot_be_added(client, make_user):
    rad = make_user("radiologist")
    r = _add_license(client, rad, "OLD-1", days=-1)
    assert r.status_code == 422 and r.json()["error"]["code"] == "license_expired"


def test_license_country_is_ethiopia_or_united_states(client, make_user):
    """Our radiologists work in Ethiopia or the United States; any other country is refused."""
    rad = make_user("radiologist")
    base = {
        "kind": "license",
        "license_number": "X-1",
        "issuing_authority": "Board",
        "expires_on": (datetime.now(UTC).date() + timedelta(days=365)).isoformat(),
        "file_name": "lic.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1000,
    }
    url = "/api/v1/radiologists/me/licenses"
    for country in ("Kenya", "ethiopia", "UK"):
        r = client.post(url, headers=rad.headers, json={**base, "country": country})
        assert r.status_code == 422, country
        assert [d["loc"][-1] for d in r.json()["error"]["details"]] == ["country"], r.text
    for country in ("ET", "US"):
        ok = client.post(url, headers=rad.headers, json={**base, "country": country})
        assert ok.status_code in (200, 201), ok.text


def test_unverified_radiologist_is_not_eligible(client, make_user, engine):
    """Coverage, alerts and reassignment count only radiologists with a verified license."""
    rad, admin, doc = make_user("radiologist"), make_user("admin"), make_user("physician")
    with engine.begin() as c:
        c.execute(text("update licenses set verified_at = null where radiologist_id = :u"), {"u": rad.id})
    case = queued_case(client, doc)
    r = client.post(
        f"/api/v1/admin/cases/{case['id']}/reassign",
        headers=admin.headers,
        json={"radiologist_id": str(rad.id), "reason": "cover"},
    )
    assert r.json()["error"]["code"] == "not_eligible"


def test_reassign_to_a_busy_radiologist_is_refused(client, make_user):
    """FR-CLM-05 applies to administrators too, and the case keeps its current reader."""
    busy, other, admin, doc = (
        make_user("radiologist"),
        make_user("radiologist"),
        make_user("admin"),
        make_user("physician"),
    )
    first, second = queued_case(client, doc), queued_case(client, doc)
    assert client.post(f"/api/v1/cases/{first['id']}/claim", headers=busy.headers).status_code == 201
    assert client.post(f"/api/v1/cases/{second['id']}/claim", headers=other.headers).status_code == 201
    r = client.post(
        f"/api/v1/admin/cases/{second['id']}/reassign",
        headers=admin.headers,
        json={"radiologist_id": str(busy.id), "reason": "cover"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "radiologist_busy"
    assert r.json()["error"]["details"]["case_id"] == first["id"]
    mine = client.get("/api/v1/me/claims", headers=other.headers).json()
    assert [x["case_id"] for x in mine] == [second["id"]]


def test_rejecting_an_applicant_releases_their_cases(client, make_user, engine):
    """A rejected radiologist cannot report, so their open case goes back to the queue."""
    rad, admin, doc = make_user("radiologist"), make_user("admin"), make_user("physician")
    case = queued_case(client, doc)
    assert client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).status_code == 201
    with engine.begin() as c:  # their license lapses before the daily check runs
        c.execute(
            text("update licenses set expires_on = :d"), {"d": datetime.now(UTC).date() - timedelta(days=1)}
        )
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/reject",
        headers=admin.headers,
        json={"reason": "license lapsed"},
    )
    assert r.json()["verification_status"] == "rejected"
    assert client.get(f"/api/v1/cases/{case['id']}", headers=admin.headers).json()["status"] == "queued"


def test_qualifications_and_cv(client, make_user, engine):
    """FR-VER-01: a degree or a PhD needs no expiry date and never gives access by itself."""
    rad, admin = make_user("radiologist", approved=False), make_user("admin")
    with engine.begin() as c:  # no practicing license at all
        c.execute(text("delete from licenses where radiologist_id = :u and kind = 'license'"), {"u": rad.id})
    base = {"file_name": "d.pdf", "content_type": "application/pdf", "size_bytes": 500}
    r = client.post(
        "/api/v1/radiologists/me/licenses",
        headers=rad.headers,
        json={**base, "kind": "qualification", "title": "PhD, Medical Imaging", "issuing_authority": "AAU"},
    )
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/v1/radiologists/me/licenses", headers=rad.headers, json={**base, "kind": "qualification"}
    )
    assert r.status_code == 422  # a qualification needs its title and institution
    r = client.post("/api/v1/radiologists/me/licenses", headers=rad.headers, json={**base, "kind": "license"})
    assert r.status_code == 422  # a license needs its number, authority, country and expiry
    assert (
        client.post(
            "/api/v1/radiologists/me/licenses", headers=rad.headers, json={**base, "kind": "cv"}
        ).status_code
        == 201
    )
    put_license_scan(engine, rad.id)
    r = client.post(
        f"/api/v1/admin/radiologists/{rad.id}/approve", headers=admin.headers, json={"reason": "checked"}
    )
    assert r.json()["error"]["code"] == "no_valid_license"
    row = next(
        x
        for x in client.get("/api/v1/admin/radiologists", headers=admin.headers).json()
        if x["user_id"] == str(rad.id)
    )
    phd = next(x for x in row["licenses"] if x["kind"] == "qualification")
    assert phd["title"] == "PhD, Medical Imaging" and phd["expires_on"] is None and phd["document_url"]


def test_admins_are_notified_when_a_radiologist_submits_documents(client, make_user, engine):
    """FR-ADM-01: each active administrator hears about every document waiting for review."""
    rad, admin, other_admin = make_user("radiologist"), make_user("admin"), make_user("admin")
    assert _add_license(client, rad, "NEW-9").status_code == 201
    with engine.begin() as c:
        rows = c.execute(
            text("select user_id, channel from notifications where type = 'radiologist.pending'")
        ).all()
    got = {(r.user_id, r.channel) for r in rows}
    for a in (admin, other_admin):
        assert (a.id, "in_app") in got and (a.id, "email") in got
    assert not any(uid == rad.id for uid, _ in got)
    feed = client.get("/api/v1/notifications", headers=admin.headers).json()
    assert any(
        n["type"] == "radiologist.pending"
        for n in (feed.get("items", feed) if isinstance(feed, dict) else feed)
    )


def test_operator_notification_stats(make_user, client):
    from jobs import ingest

    rad, _admin = make_user("radiologist"), make_user("admin")
    _add_license(client, rad, "NEW-10")
    out = ingest.handler({"ops": "notification_stats"}, None)
    assert any(g["type"] == "radiologist.pending" for g in out["groups"])


def test_coverage_check_warns_admins_about_uncovered_hours_ahead(client, make_user, engine):
    """FR-SHF-06: the daily job looks seven days ahead and tells administrators about empty hours."""
    from jobs import timers

    et = make_user("radiologist", country="ET", on_duty=False)
    us = make_user("radiologist", country="US", on_duty=False)
    admin = make_user("admin")
    week = range(7)
    for actor, tz, start, end in (
        (et, "Africa/Addis_Ababa", "08:00", "17:00"),
        (us, "America/New_York", "16:00", "02:00"),
    ):
        r = client.put(
            "/api/v1/radiologists/me/availability",
            headers=actor.headers,
            json={
                "timezone": tz,
                "windows": [{"weekday": d, "start_local": start, "end_local": end} for d in week],
            },
        )
        assert r.status_code == 200, r.text
    # Addis 00:00-17:00 is covered (New York 16:00-02:00 = Addis 00:00-10:00 in December): 17:00-24:00 is empty.
    assert timers.coverage_check(date(2026, 12, 9)) == {"days_with_gaps": 7, "admins": 1}
    assert timers.coverage_check(date(2026, 12, 9)) == {
        "days_with_gaps": 7,
        "admins": 1,
    }  # same day: no repeat
    with engine.connect() as c:
        rows = c.execute(
            text("select channel, body from notifications where user_id = :u and type = 'coverage.gap'"),
            {"u": admin.id},
        ).all()
    assert sorted(r.channel for r in rows) == ["email", "in_app"]
    assert "49 hours" in rows[0].body and "Thu 10 Dec: 17:00-24:00" in rows[0].body


def test_coverage_check_is_quiet_when_every_hour_is_covered(make_user):
    from jobs import timers

    make_user("admin")
    with_schedule = make_user("radiologist")  # every hour of every day, Addis Ababa time
    from datetime import time

    from app.db import session_scope
    from app.models import AvailabilityWindow

    with session_scope() as db:
        for d in range(7):
            db.add(
                AvailabilityWindow(
                    radiologist_id=with_schedule.id,
                    weekday=d,
                    start_local=time(0, 0),
                    end_local=time(23, 59),
                    timezone="Africa/Addis_Ababa",
                )
            )
    assert timers.coverage_check(date(2026, 12, 9)) == {"days_with_gaps": 0, "admins": 0}


def test_amharic_users_get_amharic_notifications(client, make_user, engine):
    """FR-WEB-10: a person who uses Tiragn in Amharic gets notifications in Amharic."""
    from app.db import session_scope
    from app.models import User
    from app.services import notify

    patient = make_user("patient")
    r = client.patch("/api/v1/me", headers=patient.headers, json={"language": "am"})
    assert r.status_code == 200 and r.json()["language"] == "am"
    assert client.patch("/api/v1/me", headers=patient.headers, json={"language": "fr"}).status_code == 422
    with session_scope() as db:
        user = db.get(User, patient.id)
        assert user is not None
        notify.notify(
            db,
            user,
            "report.ready",
            "Report ready for case TRG-000042",
            "Your radiology report is signed. Sign in to download it.",
            dedupe="t1",
        )
        notify.notify(
            db, user, "message.created", "New message on case TRG-000042", "Dr. Abebe sent a message."
        )
    with engine.connect() as c:
        rows = dict(
            c.execute(
                text("select title, body from notifications where user_id = :u and channel = 'in_app'"),
                {"u": patient.id},
            ).all()
        )
    assert rows["የጉዳይ TRG-000042 ሪፖርት ዝግጁ ነው"] == "የራዲዮሎጂ ሪፖርትዎ ተፈርሟል። ለማውረድ ወደ ጥራኝ ይግቡ።"
    assert rows["በጉዳይ TRG-000042 ላይ አዲስ መልዕክት"] == "Dr. Abebe መልዕክት ልከዋል።"


def test_shared_accounts_may_change_only_their_language(client, make_user, engine):
    from app.services import demo

    user = make_user("physician")
    with engine.begin() as c:
        c.execute(
            text("update users set email = :e where id = :i"),
            {"e": demo.ACCOUNTS["physician"]["email"], "i": user.id},
        )
    assert client.patch("/api/v1/me", headers=user.headers, json={"language": "am"}).status_code == 200
    assert client.patch("/api/v1/me", headers=user.headers, json={"full_name": "X Y"}).status_code == 403
