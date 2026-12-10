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


class FakeKms:
    """Real KMS semantics for MessageType=DIGEST (moto 5.2 hashes the digest a second time)."""

    def __init__(self) -> None:
        from cryptography.hazmat.primitives.asymmetric import ec

        self.arn = "arn:aws:kms:eu-north-1:000000000000:key/test-signing"
        self.private = ec.generate_private_key(ec.SECP256R1())

    def sign(self, KeyId, Message, MessageType, SigningAlgorithm):  # noqa: N803
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils

        assert MessageType == "DIGEST" and SigningAlgorithm == "ECDSA_SHA_256" and len(Message) == 32
        return {
            "Signature": self.private.sign(Message, ec.ECDSA(utils.Prehashed(hashes.SHA256()))),
            "KeyId": self.arn,
        }

    def get_public_key(self, KeyId):  # noqa: N803
        from cryptography.hazmat.primitives import serialization

        return {
            "PublicKey": self.private.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        }


def _kms_key(monkeypatch) -> str:
    from app.config import get_settings
    from app.services import signing

    fake = FakeKms()
    monkeypatch.setattr(signing, "_kms", lambda: fake)
    monkeypatch.setattr(get_settings(), "report_signing_key_id", fake.arn)
    signing.public_key_der.cache_clear()
    _kms_key.fake = fake  # type: ignore[attr-defined]
    return fake.arn


def test_signed_report_carries_a_kms_signature_anyone_can_check(client, make_user, monkeypatch, engine):
    """FR-SEC-12: the fingerprint is signed with the KMS key and checked with its public key."""
    import base64

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = _kms_key(monkeypatch)
    rep, _ = signed_report(client, make_user, monkeypatch)
    with engine.connect() as c:
        row = c.execute(
            text("select kms_signature, kms_key_id, content_sha256, signed_at from reports where id = :i"),
            {"i": rep["id"]},
        ).one()
    assert row.kms_signature and row.kms_key_id == key
    body = client.get(f"/api/v1/verify/{reports.report_code(uuid.UUID(rep['id']))}").json()
    assert body["valid"] is True and body["signature"]["valid"] is True
    assert body["signature"]["value"] == row.kms_signature

    # An outsider needs only the published public key and the signed fingerprint.
    pem = client.get("/api/v1/verify-key")
    assert pem.status_code == 200 and pem.text.startswith("-----BEGIN PUBLIC KEY-----")
    public = serialization.load_pem_public_key(pem.text.encode())
    assert isinstance(public, ec.EllipticCurvePublicKey)
    from cryptography.hazmat.primitives.asymmetric import utils

    public.verify(
        base64.b64decode(row.kms_signature),
        bytes.fromhex(row.content_sha256),
        ec.ECDSA(utils.Prehashed(hashes.SHA256())),
    )

    # The signature is locked with the report; a forged one fails the check.
    import pytest
    from sqlalchemy.exc import DBAPIError

    with pytest.raises(DBAPIError), engine.begin() as c:
        c.execute(text("update reports set kms_signature = 'AAAA' where id = :i"), {"i": rep["id"]})
    with engine.begin() as c:
        c.execute(text("set local session_replication_role = replica"))
        other = base64.b64encode(
            _kms_key.fake.sign(key, bytes(32), "DIGEST", "ECDSA_SHA_256")["Signature"]
        ).decode()
        c.execute(text("update reports set kms_signature = :s where id = :i"), {"s": other, "i": rep["id"]})
    body = client.get(f"/api/v1/verify/{reports.report_code(uuid.UUID(rep['id']))}").json()
    assert body["valid"] is False and body["signature"]["valid"] is False


def test_operator_signs_reports_signed_before_kms(client, make_user, monkeypatch, engine):
    from app.db import session_scope
    from app.services import operator

    rep, _ = signed_report(client, make_user, monkeypatch)  # no key yet: no signature
    with session_scope() as db:
        assert operator.run(db, {"ops": "sign_reports"}) == {"error": "no report signing key is configured"}
    _kms_key(monkeypatch)
    with session_scope() as db:
        assert operator.run(db, {"ops": "sign_reports"}) == {"signed": 1, "mismatched": 0}
    with session_scope() as db:
        assert operator.run(db, {"ops": "sign_reports"}) == {"signed": 0, "mismatched": 0}
    body = client.get(f"/api/v1/verify/{reports.report_code(uuid.UUID(rep['id']))}").json()
    assert body["valid"] is True and body["signature"]["valid"] is True


def test_public_key_is_404_without_a_signing_key(client):
    assert client.get("/api/v1/verify-key").status_code == 404
