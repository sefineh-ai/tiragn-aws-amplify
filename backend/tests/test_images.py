"""Putting case images back after the image store lost them (app/services/images.py)."""

from __future__ import annotations

import io
import uuid

import pydicom
from pydicom.uid import generate_uid
from test_tour import seeded  # noqa: F401  fixture
from test_uploads_ingest import _submit_dicom, make_dicom, stow  # noqa: F401  fixtures

from app import db as dbm
from app.models import Case, CaseStudy
from app.services import images, operator
from app.services.tour_data import CASES


def _uids(data: list[bytes]) -> set[str]:
    return {str(pydicom.dcmread(io.BytesIO(d)).StudyInstanceUID) for d in data}


def test_status_lists_the_cases_the_store_no_longer_has(seeded):  # noqa: F811
    with dbm.session_scope() as s:
        assert images.status(s, has=lambda uid: True) == {"cases_with_images": len(CASES), "missing": []}
        out = images.status(s, has=lambda uid: False)
    assert out["cases_with_images"] == len(CASES) and len(out["missing"]) == len(CASES)


def test_a_tour_case_comes_back_with_the_same_study_uid(seeded):  # noqa: F811
    stored = seeded["stored"]
    with dbm.session_scope() as s:
        case = s.query(Case).filter(Case.tour_key == CASES[0]["key"]).one()
        number, cid = case.case_number, case.id
        before = {r.study_instance_uid for r in s.query(CaseStudy).filter(CaseStudy.case_id == cid)}

    def fetch(series_uid):  # the same source series the seed used
        return [
            make_dicom(f"1.2.840.99.{abs(hash(series_uid)) % 10**8}", name="Lidc^Source") for _ in range(2)
        ]

    stored.clear()
    with dbm.session_scope() as s:
        out = images.restore(s, number, fetch=fetch)
    assert out == {"case_number": number, "stored": 2, "other_study": 0, "not_dicom": 0, "uploads_gone": 0}
    assert _uids(stored) == before  # the case rows need no change
    for d in stored:
        assert str(pydicom.dcmread(io.BytesIO(d)).PatientName) == number  # de-identified again


def test_an_uploaded_case_comes_back_from_its_s3_original(client, make_user, stow):  # noqa: F811
    from jobs import ingest

    patient = make_user("patient")
    study = generate_uid()
    cid = _submit_dicom(client, patient, [("a.dcm", make_dicom(study)), ("b.dcm", make_dicom(study))])
    assert ingest.ingest_case(uuid.UUID(cid)) == "queued"
    first = list(stow)
    stow.clear()
    with dbm.session_scope() as s:
        number = s.get(Case, uuid.UUID(cid)).case_number
        out = operator.run(s, {"ops": "restore_images", "case_number": number})
    assert out["stored"] == 2 and out["uploads_gone"] == 0 and out["other_study"] == 0
    assert _uids(stow) == _uids(first) == {ingest.case_uid(cid, study)}


def test_unknown_case_is_an_error():
    with dbm.session_scope() as s:
        assert images.restore(s, "TRG-999999") == {"error": "no such case"}
