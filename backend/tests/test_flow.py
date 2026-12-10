"""End-to-end through the API: onboarding, submission, queue, claim, report, signing, delivery.
AC-01, AC-03, AC-05, AC-06, AC-09; FR-AUTH-08, FR-SUB, FR-Q, FR-CLM, FR-RPT."""

from __future__ import annotations

import json
import uuid

import pytest
from conftest import CASE, PNG, queued_case, token, upload_file

from app.auth import ReauthResult


@pytest.fixture
def reauth_ok(monkeypatch):
    from app.routers import reports

    monkeypatch.setattr(reports, "reauthenticate", lambda *a, **k: ReauthResult(two_factor_enabled=True))


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["database"] is True


def test_requires_token(client):
    assert client.get("/api/v1/me").status_code == 401
    r = client.get("/api/v1/me", headers={"authorization": "Bearer nonsense"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_token"


def test_expired_and_unverified_tokens(client, engine):
    r = client.get("/api/v1/me", headers={"authorization": f"Bearer {token('a', 'a@x.test', exp_in=-60)}"})
    assert r.json()["error"]["code"] == "token_expired"
    r = client.get(
        "/api/v1/me", headers={"authorization": f"Bearer {token('a', 'a@x.test', verified=False)}"}
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "email_not_verified"


def test_onboarding(client, engine):
    from sqlalchemy import text

    with engine.begin() as c:
        c.execute(text("insert into auth.\"user\"(id, email) values ('new-1', 'new@x.test')"))
    h = {"authorization": f"Bearer {token('new-1', 'new@x.test')}"}
    r = client.get("/api/v1/me", headers=h)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "onboarding_required"
    # Admin is not self-selectable (FR-AUTH-08).
    r = client.post("/api/v1/me/onboarding", headers=h, json={"full_name": "N", "role": "admin"})
    assert r.status_code == 422
    r = client.post(
        "/api/v1/me/onboarding",
        headers=h,
        json={"full_name": "New Physician", "role": "physician", "timezone": "Africa/Addis_Ababa"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "physician"
    assert (
        client.post(
            "/api/v1/me/onboarding", headers=h, json={"full_name": "x", "role": "patient"}
        ).status_code
        == 409
    )
    assert client.get("/api/v1/me", headers=h).json()["email"] == "new@x.test"


def test_full_case_lifecycle(client, make_user, sent, reauth_ok):
    patient = make_user("patient")
    rad = make_user("radiologist", country="US")
    case = queued_case(client, patient, priority="urgent")
    assert case["case_number"].startswith("TRG-")
    assert case["target_due_at"] is not None

    # Queue shows the case without the patient's identity (FR-SEC-01).
    q = client.get("/api/v1/queue", headers=rad.headers).json()
    assert [c["id"] for c in q["cases"]] == [case["id"]]
    assert "patient_name" not in q["cases"][0]
    # Before claiming, the radiologist cannot open the case (AC-08).
    assert client.get(f"/api/v1/cases/{case['id']}", headers=rad.headers).status_code == 403

    r = client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers)
    assert r.status_code == 201, r.text
    detail = client.get(f"/api/v1/cases/{case['id']}", headers=rad.headers).json()
    assert detail["status"] == "claimed"
    assert detail["patient_name"] == "Demo Patient"

    templates = client.get("/api/v1/report-templates?modality=DX&body_part=CHEST", headers=rad.headers).json()
    assert templates[0]["name"] == "Chest X-ray"
    r = client.post(
        f"/api/v1/cases/{case['id']}/report", headers=rad.headers, json={"template_id": templates[0]["id"]}
    )
    assert r.status_code == 201, r.text
    report = r.json()
    assert report["sections"]["clinical_information"] == "Cough for two weeks"
    assert client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()["status"] == "in_review"

    # Signing needs Findings and Impression.
    r = client.post(
        f"/api/v1/reports/{report['id']}/sign",
        headers=rad.headers,
        json={"password": "x" * 12, "totp_code": "123456"},
    )
    assert r.status_code == 422
    sections = {**report["sections"], "findings": "Clear lungs.", "impression": "Normal chest."}
    r = client.put(
        f"/api/v1/reports/{report['id']}",
        headers=rad.headers,
        json={"sections": sections, "critical_finding": True},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/v1/reports/{report['id']}/sign",
        headers=rad.headers,
        json={"password": "x" * 12, "totp_code": "123456"},
    )
    assert r.status_code == 200, r.text
    signed = r.json()
    assert signed["status"] == "signed"
    assert len(signed["content_sha256"]) == 64
    assert signed["integrity_ok"] is True
    assert ("", {"kind": "report", "report_id": report["id"], "addendum_id": None}) in sent

    # Signed reports never change (FR-RPT-05): the claim has ended, so editing is refused,
    # and the database trigger refuses it too.
    r = client.put(f"/api/v1/reports/{report['id']}", headers=rad.headers, json={"sections": sections})
    assert r.status_code == 403

    # The PDF job renders, stores and notifies (email + SMS, extra critical SMS).
    from jobs import pdf

    assert pdf.process({"kind": "report", "report_id": report["id"]}) == "report"
    assert pdf.process({"kind": "report", "report_id": report["id"]}) == "report"  # idempotent
    notes = client.get("/api/v1/notifications", headers=patient.headers).json()
    assert {n["type"] for n in notes} >= {"report.ready", "report.critical"}

    r = client.get(f"/api/v1/reports/{report['id']}/pdf", headers=patient.headers)
    assert r.status_code == 200, r.text
    assert "X-Amz-Expires=900" in r.json()["url"]
    stranger = make_user("patient")
    assert client.get(f"/api/v1/reports/{report['id']}/pdf", headers=stranger.headers).status_code == 403

    # Addendum: original unchanged, case amended, addendum delivered (AC-09).
    r = client.post(
        f"/api/v1/reports/{report['id']}/addenda",
        headers=rad.headers,
        json={"text": "Comparison with prior: unchanged.", "password": "x" * 12, "totp_code": "123456"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["content_sha256"] == signed["content_sha256"]
    assert len(r.json()["addenda"]) == 1
    assert client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()["status"] == "amended"


def test_signing_without_two_factor(client, make_user, monkeypatch, capsys):
    from app.routers import reports

    monkeypatch.setattr(reports, "reauthenticate", lambda *a, **k: ReauthResult(two_factor_enabled=False))
    patient, rad = make_user("patient"), make_user("radiologist")
    case = queued_case(client, patient)
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers)
    rep = client.post(f"/api/v1/cases/{case['id']}/report", headers=rad.headers, json={}).json()
    client.put(
        f"/api/v1/reports/{rep['id']}",
        headers=rad.headers,
        json={"sections": {"findings": "a", "impression": "b"}},
    )
    r = client.post(
        f"/api/v1/reports/{rep['id']}/sign",
        headers=rad.headers,
        json={"password": "x" * 12},
    )
    assert r.status_code == 200, r.text  # password only: two-factor is optional
    # the turnaround reaches CloudWatch as a metric (embedded metric format), with no patient data
    emf = [json.loads(x) for x in capsys.readouterr().out.splitlines() if '"_aws"' in x]
    assert len(emf) == 1
    assert emf[0]["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [["Environment", "Shift"]]
    assert emf[0]["Shift"] in ("day", "night") and emf[0]["ReportTurnaroundMinutes"] >= 0


def test_physician_submits_for_patient_and_both_see_case(client, make_user):
    physician = make_user("physician")
    case = queued_case(client, physician)
    assert case["referring_physician_id"] == str(physician.id)
    assert client.get(f"/api/v1/cases/{case['id']}", headers=physician.headers).status_code == 200


def test_patient_links_referring_physician(client, make_user):
    patient, physician = make_user("patient"), make_user("physician")
    r = client.post(
        "/api/v1/cases",
        headers=patient.headers,
        json={**CASE, "referring_physician_email": physician.email.upper()},
    )
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    assert client.get(f"/api/v1/cases/{cid}", headers=physician.headers).status_code == 200
    assert [c["id"] for c in client.get("/api/v1/cases", headers=physician.headers).json()] == [cid]
    r = client.post(
        "/api/v1/cases", headers=patient.headers, json={**CASE, "referring_physician_email": "no@x.test"}
    )
    assert r.json()["error"]["code"] == "physician_not_found"


def test_radiologist_cannot_submit(client, make_user):
    rad = make_user("radiologist")
    assert client.post("/api/v1/cases", headers=rad.headers, json=CASE).status_code == 403


def test_cancel_before_claim_only(client, make_user):
    patient, rad = make_user("patient"), make_user("radiologist")
    case = queued_case(client, patient)
    other = queued_case(client, patient)
    assert (
        client.post(f"/api/v1/cases/{case['id']}/cancel", headers=patient.headers).json()["status"]
        == "cancelled"
    )
    client.post(f"/api/v1/cases/{other['id']}/claim", headers=rad.headers)
    r = client.post(f"/api/v1/cases/{other['id']}/cancel", headers=patient.headers)
    assert r.status_code == 409


def test_submit_needs_files(client, make_user):
    patient = make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    r = client.post(f"/api/v1/cases/{cid}/submit", headers=patient.headers)
    assert r.json()["error"]["code"] == "no_files"


def test_file_download_link(client, make_user):
    patient = make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    up = upload_file(client, patient, cid, PNG)
    url = f"/api/v1/cases/{cid}/files/{up['file_id']}/download"
    # FR-VIEW-05: the owner does not open the images they sent; an admin does.
    assert client.get(url, headers=patient.headers).json()["error"]["code"] == "forbidden"
    r = client.get(url, headers=make_user("admin").headers)
    assert r.status_code == 200
    assert r.json()["expires_in"] == 900
    other = make_user("patient")
    assert (
        client.get(f"/api/v1/cases/{cid}/files/{up['file_id']}/download", headers=other.headers).status_code
        == 403
    )


def test_unknown_case_is_404_and_audited(client, make_user, engine):
    from sqlalchemy import text

    patient = make_user("patient")
    assert client.get(f"/api/v1/cases/{uuid.uuid4()}", headers=patient.headers).status_code == 404
    with engine.connect() as c:
        assert (
            c.execute(text("select count(*) from audit_logs where action = 'access.denied'")).scalar_one()
            == 1
        )


def test_suspended_user_blocked(client, make_user, engine):
    from sqlalchemy import text

    patient = make_user("patient")
    with engine.begin() as c:
        c.execute(text("update users set status = 'suspended' where id = :i"), {"i": patient.id})
    r = client.get("/api/v1/me", headers=patient.headers)
    assert r.json()["error"]["code"] == "account_suspended"
