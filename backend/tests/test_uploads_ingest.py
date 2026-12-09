"""Resumable uploads, content checks, DICOM ingestion and the DICOMweb proxy.
AC-02, AC-08; FR-SUB-04, FR-SEC-09, FR-DCM-01/04/07, FR-VIEW-01, FR-SEC-02."""

from __future__ import annotations

import io
import uuid

import boto3
import pydicom
import pytest
from conftest import CASE, PNG, upload_file
from pydicom.dataset import FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid
from sqlalchemy import text

from app.services import filecheck


def make_dicom(study: str, name: str = "Real^Patient") -> bytes:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.1"
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = pydicom.Dataset()
    ds.file_meta = meta
    ds.preamble = b"\0" * 128
    ds.SOPClassUID = meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = study
    ds.SeriesInstanceUID = generate_uid()
    ds.PatientName = name
    ds.PatientID = "MRN-123"
    ds.PatientBirthDate = "19800101"
    ds.Modality = "CR"
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


@pytest.mark.parametrize(
    ("kind", "head", "ok"),
    [
        ("dicom_upload", b"\0" * 128 + b"DICM", True),
        ("dicom_upload", b"PK\x03\x04" + b"\0" * 128, True),
        ("image", PNG, True),
        ("image", b"\xff\xd8\xff\xe0" + b"\0" * 128, True),
        ("document", b"%PDF-1.7" + b"\0" * 128, True),
        ("image", b"%PDF-1.7" + b"\0" * 128, False),
        ("document", b"MZ\x90\0" + b"\0" * 128, False),
        ("image", b"\x7fELF" + b"\0" * 128, False),
        ("image", b"hello world" * 20, False),
    ],
)
def test_filecheck(kind, head, ok):
    assert (filecheck.check(kind, head)[1] is None) is ok


def test_executable_upload_is_rejected_and_deleted(client, make_user):
    patient = make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    out = upload_file(client, patient, cid, b"MZ" + b"\0" * 200, name="evil.png")
    assert out["status"] == "rejected"
    assert "Executable" in out["rejection_reason"]
    keys = (
        boto3.client("s3", region_name="eu-north-1").list_objects_v2(Bucket="tiragn-test").get("KeyCount", 0)
    )
    assert keys == 0


def test_resumable_upload(client, make_user):
    """AC-02: after a dropped connection the client learns which parts S3 has and resumes."""
    patient = make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    part = 5 * 1024 * 1024
    body = PNG + b"\1" * (part * 2 + 100 - len(PNG))
    r = client.post(
        f"/api/v1/cases/{cid}/uploads",
        headers=patient.headers,
        json={"file_name": "big.png", "content_type": "image/png", "size_bytes": len(body), "kind": "image"},
    )
    start = r.json()
    assert start["part_count"] == 3
    assert sorted(int(k) for k in start["parts"]) == [1, 2, 3]
    with __import__("app.db", fromlist=["session_scope"]).session_scope() as s:
        from app.models import CaseFile

        key = s.get(CaseFile, uuid.UUID(start["file_id"])).s3_key
    s3 = boto3.client("s3", region_name="eu-north-1")
    s3.upload_part(Bucket="tiragn-test", Key=key, UploadId=start["upload_id"], PartNumber=1, Body=body[:part])
    # ...connection drops; the browser asks where it stands.
    r = client.post(
        f"/api/v1/cases/{cid}/uploads/{start['file_id']}/parts",
        headers=patient.headers,
        json={"part_numbers": [2, 3, 99]},
    )
    status = r.json()
    assert status["uploaded_parts"] == [1]
    assert sorted(int(k) for k in status["parts"]) == [2, 3]
    s3.upload_part(
        Bucket="tiragn-test", Key=key, UploadId=start["upload_id"], PartNumber=2, Body=body[part : 2 * part]
    )
    s3.upload_part(
        Bucket="tiragn-test", Key=key, UploadId=start["upload_id"], PartNumber=3, Body=body[2 * part :]
    )
    done = client.post(
        f"/api/v1/cases/{cid}/uploads/{start['file_id']}/complete", headers=patient.headers
    ).json()
    assert done == {
        "file_id": start["file_id"],
        "status": "uploaded",
        "rejection_reason": None,
        "size_bytes": len(body),
    }
    again = client.post(f"/api/v1/cases/{cid}/uploads/{start['file_id']}/complete", headers=patient.headers)
    assert again.json()["error"]["code"] == "upload_finished"


def test_upload_size_limit_and_ownership(client, make_user, engine):
    patient, other = make_user("patient"), make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    with engine.begin() as c:
        c.execute(
            text(
                "insert into settings(key, value) values ('max_case_upload_bytes', '1000') "
                "on conflict (key) do update set value = excluded.value"
            )
        )
    r = client.post(
        f"/api/v1/cases/{cid}/uploads",
        headers=patient.headers,
        json={"file_name": "a.png", "content_type": "image/png", "size_bytes": 2000, "kind": "image"},
    )
    assert r.json()["error"]["code"] == "case_too_large"
    r = client.post(
        f"/api/v1/cases/{cid}/uploads",
        headers=other.headers,
        json={"file_name": "a.png", "content_type": "image/png", "size_bytes": 10, "kind": "image"},
    )
    assert r.status_code == 403


def test_abort_upload(client, make_user):
    patient = make_user("patient")
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    start = client.post(
        f"/api/v1/cases/{cid}/uploads",
        headers=patient.headers,
        json={"file_name": "a.png", "content_type": "image/png", "size_bytes": 10, "kind": "image"},
    ).json()
    assert (
        client.delete(f"/api/v1/cases/{cid}/uploads/{start['file_id']}", headers=patient.headers).status_code
        == 204
    )
    files = client.get(f"/api/v1/cases/{cid}", headers=patient.headers).json()["files"]
    assert files[0]["upload_status"] == "rejected"


@pytest.fixture
def stow(monkeypatch):
    from app.services import dicomweb

    stored: list[bytes] = []

    class R:
        status_code = 200

    def fake(parts):
        stored.extend(parts)
        return R()

    monkeypatch.setattr(dicomweb, "stow", fake)
    return stored


def _submit_dicom(client, patient, files: list[tuple[str, bytes]]) -> str:
    cid = client.post("/api/v1/cases", headers=patient.headers, json=CASE).json()["id"]
    for name, data in files:
        out = upload_file(
            client, patient, cid, data, kind="dicom_upload", name=name, ctype="application/dicom"
        )
        assert out["status"] == "uploaded", out
    r = client.post(f"/api/v1/cases/{cid}/submit", headers=patient.headers)
    assert r.json()["status"] == "submitted"
    return cid


def test_ingest_deidentifies_and_queues(client, make_user, sent, stow, engine):
    import zipfile

    from jobs import ingest

    patient = make_user("patient")
    study = generate_uid()
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("a.dcm", make_dicom(study))
        z.writestr("b.dcm", make_dicom(study))
        z.writestr("readme.txt", "not dicom")
    cid = _submit_dicom(client, patient, [("study.zip", zbuf.getvalue()), ("c.dcm", make_dicom(study))])
    assert ("", {"kind": "ingest", "case_id": cid}) in sent
    result = ingest.handler({"Records": [{"messageId": "m1", "body": f'{{"case_id": "{cid}"}}'}]}, None)
    assert result == {"batchItemFailures": []}
    assert len(stow) == 3
    for data in stow:  # FR-DCM-07: identity removed before storage
        ds = pydicom.dcmread(io.BytesIO(data))
        assert str(ds.PatientName).startswith("TRG-")
        assert "PatientBirthDate" not in ds
    case = client.get(f"/api/v1/cases/{cid}", headers=patient.headers).json()
    assert case["status"] == "queued"
    # De-identification also gives the study new UIDs, unique to this case (PS3.15).
    assert case["studies"][0]["study_instance_uid"] == ingest.case_uid(cid, study) != study
    assert {str(pydicom.dcmread(io.BytesIO(d)).StudyInstanceUID) for d in stow} == {
        ingest.case_uid(cid, study)
    }
    assert case["studies"][0]["instance_count"] == 3
    reasons = {f["file_name"]: f["rejection_reason"] for f in case["files"]}
    assert "1 of 3" in reasons["study.zip"]  # FR-DCM-04: listed, the rest still ingests
    # Idempotent: a redelivered message does nothing.
    assert ingest.ingest_case(uuid.UUID(cid)) == "skipped"


def test_ingest_failure_notifies(client, make_user, stow):
    from jobs import ingest

    patient = make_user("patient")
    bad = b"\0" * 128 + b"DICM" + b"garbage" * 10
    cid = _submit_dicom(client, patient, [("x.dcm", bad)])
    assert ingest.ingest_case(uuid.UUID(cid)) == "ingest_failed"
    case = client.get(f"/api/v1/cases/{cid}", headers=patient.headers).json()
    assert case["status"] == "ingest_failed"
    notes = client.get("/api/v1/notifications", headers=patient.headers).json()
    assert notes[0]["type"] == "case.ingest_failed"


def test_sqs_batch_reports_bad_message():
    from jobs.common import sqs_batch

    out = sqs_batch(
        {"Records": [{"messageId": "a", "body": "not json"}, {"messageId": "b", "body": "{}"}]},
        lambda body: None,
    )
    assert out == {"batchItemFailures": [{"itemIdentifier": "a"}]}


# --------------------------------------------------------------------------- DICOMweb proxy


@pytest.fixture
def proxy(monkeypatch):
    from fastapi.testclient import TestClient

    from app.services import dicomweb
    from dicomweb_proxy.app import app

    calls: list[tuple[str, str]] = []

    def fake(path, query, headers):
        calls.append((path, query))
        return 200, {"content-type": "application/dicom+json"}, iter([b"[", b"]"])

    monkeypatch.setattr(dicomweb, "stream_get", fake)
    c = TestClient(app, raise_server_exceptions=False)
    c.calls = calls  # type: ignore[attr-defined]
    return c


def test_proxy_access_rule(client, make_user, proxy, engine):
    """AC-08 / FR-SEC-01: only people tied to the case get pixels; others are refused and audited."""
    from conftest import queued_case

    patient, rad, stranger = make_user("patient"), make_user("radiologist"), make_user("radiologist")
    case = queued_case(client, patient)
    uid = "1.2.3.4.5"
    with engine.begin() as c:
        c.execute(
            text(
                "insert into case_studies(case_id, study_instance_uid, datastore_id, ingest_status) "
                "values (:c, :u, 'orthanc-local', 'imported')"
            ),
            {"c": case["id"], "u": uid},
        )
    url = f"/dicomweb/studies/{uid}/series"
    assert proxy.get(url).status_code == 401
    assert proxy.get(url, headers=rad.headers).status_code == 403  # not claimed yet
    client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers)
    r = proxy.get(url, headers=rad.headers)
    assert r.status_code == 200
    assert r.content == b"[]"
    assert r.headers["cache-control"].startswith("private")
    assert proxy.get(url, headers=stranger.headers).status_code == 403
    assert proxy.get(url, headers=patient.headers).status_code == 403  # FR-VIEW-05: owners do not view images
    assert proxy.get("/dicomweb/studies/not-a-uid/series", headers=rad.headers).status_code == 404
    # An open search (OHIF's prior-studies lookup) gets an empty answer and never reaches the store.
    calls = len(proxy.calls)
    open_search = proxy.get("/dicomweb/studies?00100020=TRG-1&limit=101", headers=rad.headers)
    assert open_search.status_code == 200 and open_search.json() == [] and len(proxy.calls) == calls
    assert proxy.get("/dicomweb/workitems", headers=rad.headers).status_code == 404
    assert proxy.get("/health").json() == {"status": "ok"}
    with engine.connect() as c:
        denied = c.execute(
            text("select count(*) from audit_logs where action = 'access.denied' and target_type = 'study'")
        ).scalar_one()
        viewed = c.execute(
            text("select count(*) from audit_logs where action = 'image.accessed'")
        ).scalar_one()
    assert denied == 3  # the unclaimed radiologist, the stranger and the owner (FR-VIEW-05)
    assert viewed == 1
    assert proxy.calls == [(f"studies/{uid}/series", "")]


def test_healthimaging_signing_and_url(monkeypatch):
    from app.config import get_settings
    from app.services import dicomweb

    s = get_settings()
    monkeypatch.setattr(s, "dicomweb_backend", "healthimaging")
    monkeypatch.setattr(s, "healthimaging_datastore_id", "ds123")
    assert dicomweb.base_url() == "https://dicom-medical-imaging.eu-west-1.amazonaws.com/datastore/ds123"
    signed = dicomweb._sign("GET", dicomweb.base_url() + "/studies/1.2", {"accept": "application/dicom+json"})
    assert signed["Authorization"].startswith("AWS4-HMAC-SHA256")
    assert "/eu-west-1/medical-imaging/aws4_request" in signed["Authorization"]


def test_proxy_refuses_other_routes_and_filters_query(client, make_user, proxy, engine):
    """Only DICOMweb study resources leave the proxy: no ".." into the image server's own REST
    API, and a study search cannot be widened to other studies."""
    from conftest import queued_case

    patient = make_user("patient")
    case = queued_case(client, patient)
    uid = "1.2.3.4.6"
    with engine.begin() as c:
        c.execute(
            text(
                "insert into case_studies(case_id, study_instance_uid, datastore_id, ingest_status) "
                "values (:c, :u, 'orthanc-local', 'imported')"
            ),
            {"c": case["id"], "u": uid},
        )
    h = make_user("admin").headers  # someone allowed to view images
    for bad in (
        f"studies/{uid}/../../patients",
        f"studies/{uid}/%2e%2e/%2e%2e/instances",
        f"studies/{uid}/series/1.2/bulk/7fe00010",
        f"studies/{uid}/series/1.2/instances/1.3/bulk/7fe00010/../../../../x",
        "instances",
        f"studies/{uid}/x",
    ):
        assert proxy.get(f"/dicomweb/{bad}", headers=h).status_code == 404, bad
    two = f"/dicomweb/studies?StudyInstanceUID={uid}&StudyInstanceUID=9.9.9"
    assert proxy.get(two, headers=h).status_code == 400
    assert (
        proxy.get(f"/dicomweb/studies?StudyInstanceUID={uid}&PatientName=*&limit=5", headers=h).status_code
        == 200
    )
    r = proxy.get(
        f"/dicomweb/studies/{uid}/series/1.5/instances/1.6/frames/1,2/rendered?window=40,400,linear&x=1",
        headers=h,
    )
    assert r.status_code == 200
    assert (
        proxy.get(
            f"/dicomweb/studies/{uid}/series/1.5/instances/1.6/bulk/0040a730/0/7fe00010", headers=h
        ).status_code
        == 200
    )
    assert proxy.calls == [
        ("studies", f"StudyInstanceUID={uid}&limit=5"),
        (f"studies/{uid}/series/1.5/instances/1.6/frames/1,2/rendered", "window=40%2C400%2Clinear"),
        (f"studies/{uid}/series/1.5/instances/1.6/bulk/0040a730/0/7fe00010", ""),
    ]


def test_proxy_same_study_in_two_cases(client, make_user, proxy, engine):
    """A study UID in two cases: the radiologist holding either case sees it; the owners
    (FR-VIEW-05) and an unrelated radiologist do not."""
    from conftest import queued_case

    a, b = make_user("patient"), make_user("patient")
    rad, other_rad = make_user("radiologist"), make_user("radiologist")
    uid = "1.2.3.4.7"
    cases = []
    for owner in (a, b):
        case = queued_case(client, owner)
        cases.append(case)
        with engine.begin() as c:
            c.execute(
                text(
                    "insert into case_studies(case_id, study_instance_uid, datastore_id, ingest_status) "
                    "values (:c, :u, 'orthanc-local', 'imported')"
                ),
                {"c": case["id"], "u": uid},
            )
    client.post(f"/api/v1/cases/{cases[1]['id']}/claim", headers=rad.headers)
    url = f"/dicomweb/studies/{uid}/series"
    assert proxy.get(url, headers=rad.headers).status_code == 200  # access through the second case
    assert proxy.get(url, headers=other_rad.headers).status_code == 403
    assert proxy.get(url, headers=a.headers).status_code == 403
    assert proxy.get(url, headers=b.headers).status_code == 403
