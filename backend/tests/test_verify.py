"""Public report verification by certificate ID / QR code (FR-RPT-06)."""

from __future__ import annotations

import uuid

from conftest import queued_case
from sqlalchemy import text

from app.auth import ReauthResult
from app.services import reports


def signed_report(client, make_user, monkeypatch):
    from app.routers import reports as rr

    monkeypatch.setattr(rr, "reauthenticate", lambda *a, **k: ReauthResult(two_factor_enabled=False))
    patient, rad = make_user("patient"), make_user("radiologist")
    case = queued_case(client, patient)
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers)
    rep = client.post(f"/api/v1/cases/{case['id']}/report", headers=rad.headers, json={}).json()
    client.put(
        f"/api/v1/reports/{rep['id']}",
        headers=rad.headers,
        json={"sections": {"findings": "a", "impression": "b"}},
    )
    assert (
        client.post(
            f"/api/v1/reports/{rep['id']}/sign", headers=rad.headers, json={"password": "x" * 12}
        ).status_code
        == 200
    )
    return rep, case


def test_report_code_round_trip():
    rid = uuid.UUID("9f6b61c3-948d-4fe0-b07c-d5638b6eee86")
    code = reports.report_code(rid)
    assert code == "RPT-9F6B-61C3-948D"
    assert reports.parse_report_code(code) == "9f6b61c3-948d"
    assert reports.parse_report_code("rpt-9f6b-61c3-948d") == "9f6b61c3-948d"
    assert reports.parse_report_code("RPT-XYZ") is None
    assert reports.verify_url(rid).endswith("/verify/RPT-9F6B-61C3-948D")


def test_anyone_can_verify_a_signed_report_without_patient_details(client, make_user, monkeypatch, engine):
    rep, case = signed_report(client, make_user, monkeypatch)
    code = reports.report_code(uuid.UUID(rep["id"]))
    r = client.get(f"/api/v1/verify/{code}")  # no token
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["report_id"] == code and body["valid"] is True and body["case_number"] == case["case_number"]
    assert body["signed_by"] and body["signed_at"] and body["sha256"]
    assert "patient" not in str(body).lower()

    with engine.begin() as c:  # a changed report no longer verifies (test bypasses the lock trigger)
        c.execute(text("set local session_replication_role = replica"))
        c.execute(
            text('update reports set sections = \'{"findings": "changed"}\'::jsonb where id = :i'),
            {"i": rep["id"]},
        )
    assert client.get(f"/api/v1/verify/{code}").json()["valid"] is False


def test_unknown_or_malformed_ids_are_not_found(client):
    assert client.get("/api/v1/verify/RPT-0000-0000-0000").status_code == 404
    assert client.get("/api/v1/verify/hello").status_code == 404


def test_pdf_has_report_id_and_qr_code():
    from app.services.pdf import ReportDoc, to_html

    d = ReportDoc(
        facility_name="Tiragn",
        facility_address="",
        case_number="TRG-000001",
        patient_name="P",
        patient_sex="U",
        patient_dob="Unknown",
        modality="CT",
        body_part="Chest",
        priority="Routine",
        sections=[("Findings", "a")],
        critical=False,
        radiologist_name="Dr. A B",
        radiologist_credentials="",
        signed_at_local="08 Dec 2026 02:39 EAT",
        content_sha256="ab",
        addenda=[],
        report_code="RPT-9F6B-61C3-948D",
        verify_url="https://tiragn.amplify.app/verify/RPT-9F6B-61C3-948D",
    )
    html = to_html(d)
    assert "RPT-9F6B-61C3-948D" in html and "class='qr' src='data:image/svg+xml" in html
