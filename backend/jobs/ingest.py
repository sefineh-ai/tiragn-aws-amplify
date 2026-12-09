"""DICOM ingestion worker (FR-DCM-01, 02, 04, 06, 07; SRS 3.2 "Upload and ingestion").

For one submitted case: read every uploaded DICOM file or ZIP from S3, validate each instance
(128-byte preamble + "DICM"), optionally de-identify it, group by StudyInstanceUID and store it
with STOW-RS (HealthImaging, or Orthanc locally). Invalid files are listed with a reason and
the valid ones still ingest. Then the case is queued. Idempotent: a case that is no longer
submitted/ingesting is skipped, and re-storing an instance is harmless.
"""

from __future__ import annotations

import io
import logging
import tempfile
import uuid
import zipfile
from collections import defaultdict
from typing import Any

import pydicom
from pydicom.errors import InvalidDicomError
from pydicom.uid import generate_uid
from sqlalchemy import select

from app import settings_store
from app.config import get_settings
from app.db import session_scope
from app.models import Case, CaseFile, CaseStudy, User
from app.services import cases as svc
from app.services import dicomweb, notify, storage
from jobs.common import sqs_batch

log = logging.getLogger("tiragn.ingest")

STOW_BATCH_BYTES = 40 * 1024 * 1024
MAX_MEMBERS = 5000
MAX_ATTEMPTS = 3  # the ingest queue's maxReceiveCount (infra/lib/tiragn-stack.ts)
# FR-DCM-07: tags that identify a patient (DICOM PS3.15 basic profile subset).
PHI_TAGS = [
    "PatientName",
    "PatientID",
    "PatientBirthDate",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "OtherPatientIDs",
    "OtherPatientNames",
    "PatientMotherBirthName",
    "ReferringPhysicianName",
    "InstitutionName",
    "InstitutionAddress",
    "AccessionNumber",
    "PerformingPhysicianName",
    "OperatorsName",
    "MedicalRecordLocator",
    "EthnicGroup",
    "PatientComments",
]


def is_dicom(head: bytes) -> bool:
    return len(head) >= 132 and head[128:132] == b"DICM"


UID_TAGS = ["StudyInstanceUID", "SeriesInstanceUID", "SOPInstanceUID", "FrameOfReferenceUID"]


def case_uid(case_key: str, original: str) -> str:
    """The same original UID in the same case always maps to the same new UID (so a retry
    stores the same instances), and two cases never share one (PS3.15 basic profile)."""
    return generate_uid(entropy_srcs=[case_key, original])


def deidentify(ds: pydicom.Dataset, case_number: str, case_key: str) -> None:
    for tag in PHI_TAGS:
        if tag in ds:
            delattr(ds, tag)
    ds.PatientName = case_number
    ds.PatientID = case_number
    ds.PatientIdentityRemoved = "YES"
    ds.DeidentificationMethod = "Tiragn basic profile"
    ds.remove_private_tags()
    for tag in UID_TAGS:
        if tag in ds and ds.get(tag):
            setattr(ds, tag, case_uid(case_key, str(ds.get(tag))))
    meta = getattr(ds, "file_meta", None)
    if meta is not None and "SOPInstanceUID" in ds:
        meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID


def parse_instance(data: bytes, case_number: str, strip: bool, case_key: str = "") -> tuple[str, str, bytes]:
    """Validate one instance; return (study_uid, series_uid, bytes to store)."""
    if not is_dicom(data[:132]):
        raise InvalidDicomError("missing DICM marker")
    ds = pydicom.dcmread(io.BytesIO(data), force=False)
    study = str(ds.get("StudyInstanceUID", "") or "")
    series = str(ds.get("SeriesInstanceUID", "") or "")
    if not study or not series or "SOPInstanceUID" not in ds:
        raise InvalidDicomError("missing study, series or instance UID")
    if strip:
        deidentify(ds, case_number, case_key or case_number)
        buf = io.BytesIO()
        ds.save_as(buf, enforce_file_format=True)
        data = buf.getvalue()
        study, series = str(ds.StudyInstanceUID), str(ds.SeriesInstanceUID)
    return study, series, data


def iter_file_instances(f: CaseFile) -> list[tuple[str, bytes]]:
    """(member name, bytes) for a single DICOM file or every member of a ZIP."""
    head = storage.read_range(f.s3_key, 132)
    if head.startswith(b"PK\x03\x04"):
        with tempfile.TemporaryFile() as tmp:
            for chunk in storage.get_stream(f.s3_key).iter_chunks(1024 * 1024):
                tmp.write(chunk)
            tmp.seek(0)
            out = []
            with zipfile.ZipFile(tmp) as zf:
                members = [m for m in zf.infolist() if not m.is_dir()][:MAX_MEMBERS]
                for m in members:
                    if m.file_size > 512 * 1024 * 1024:
                        continue
                    out.append((m.filename, zf.read(m)))
            return out
    return [(f.file_name, storage.get_bytes(f.s3_key))]


def store_instances(instances: list[bytes]) -> None:
    batch: list[bytes] = []
    size = 0
    for data in instances:
        if batch and size + len(data) > STOW_BATCH_BYTES:
            _stow(batch)
            batch, size = [], 0
        batch.append(data)
        size += len(data)
    if batch:
        _stow(batch)


def _stow(batch: list[bytes]) -> None:
    resp = dicomweb.stow(batch)
    if resp.status_code >= 400 and resp.status_code != 409:
        raise RuntimeError(f"STOW-RS failed with HTTP {resp.status_code}")


def find_image_set(study_uid: str) -> str | None:
    """FR-DCM-02: the HealthImaging image set that holds this study."""
    s = get_settings()
    if s.dicomweb_backend != "healthimaging":
        return None
    import boto3

    client = boto3.client("medical-imaging", region_name=s.healthimaging_region)
    resp = client.search_image_sets(
        datastoreId=s.healthimaging_datastore_id,
        searchCriteria={"filters": [{"values": [{"DICOMStudyInstanceUID": study_uid}], "operator": "EQUAL"}]},
    )
    sets = resp.get("imageSetsMetadataSummaries", [])
    return sets[0]["imageSetId"] if sets else None


def ingest_case(case_id: uuid.UUID, attempt: int = 1) -> str:
    with session_scope() as db:
        case = db.scalar(select(Case).where(Case.id == case_id).with_for_update())
        if case is None or case.status not in {"submitted", "ingesting"}:
            return "skipped"
        if case.status == "submitted":
            svc.transition(db, case, "ingesting", None)
        case_number = case.case_number
        strip = bool(settings_store.get(db, "deidentify_on_ingest"))
        files = list(
            db.scalars(
                select(CaseFile).where(
                    CaseFile.case_id == case.id,
                    CaseFile.kind == "dicom_upload",
                    CaseFile.upload_status == "uploaded",
                )
            )
        )
        file_refs = [(f.id, f.s3_key, f.file_name) for f in files]

    by_study: dict[str, dict[str, Any]] = defaultdict(lambda: {"series": set(), "data": []})
    rejections: dict[uuid.UUID, str] = {}
    for fid, key, name in file_refs:
        f = CaseFile(id=fid, s3_key=key, file_name=name)
        bad = 0
        members = iter_file_instances(f)
        for _member, data in members:
            try:
                study, series, stored = parse_instance(data, case_number, strip, str(case_id))
            except Exception:  # noqa: BLE001 - FR-DCM-04: list it, keep going
                bad += 1
                continue
            by_study[study]["series"].add(series)
            by_study[study]["data"].append(stored)
        if bad and bad == len(members):
            rejections[fid] = "No valid DICOM images in this file"
        elif bad:
            rejections[fid] = f"{bad} of {len(members)} files were not valid DICOM and were skipped"

    results: dict[str, dict[str, Any]] = {}
    for study, info in by_study.items():
        try:
            store_instances(info["data"])
            results[study] = {
                "ok": True,
                "image_set_id": find_image_set(study),
                "series": len(info["series"]),
                "instances": len(info["data"]),
            }
        except Exception as exc:  # noqa: BLE001
            log.exception("study import failed", extra={"case_id": str(case_id)})
            results[study] = {
                "ok": False,
                "error": str(exc)[:300],
                "series": len(info["series"]),
                "instances": len(info["data"]),
            }

    if results and not any(r["ok"] for r in results.values()) and attempt < MAX_ATTEMPTS:
        # The image store failed (down, restarting, full): let SQS deliver the message again
        # rather than tell the submitter their images are unreadable. The last try records it.
        raise RuntimeError(f"image store did not accept case {case_id}; attempt {attempt}")

    with session_scope() as db:
        case = db.scalar(select(Case).where(Case.id == case_id).with_for_update())
        if case is None or case.status != "ingesting":
            return "skipped"
        s = get_settings()
        for study, r in results.items():
            row = db.scalar(
                select(CaseStudy).where(CaseStudy.case_id == case.id, CaseStudy.study_instance_uid == study)
            )
            if row is None:
                row = CaseStudy(case_id=case.id, study_instance_uid=study)
                db.add(row)
            row.datastore_id = s.healthimaging_datastore_id or "orthanc-local"
            row.image_set_id = r.get("image_set_id")
            row.series_count, row.instance_count = r["series"], r["instances"]
            row.ingest_status = "imported" if r["ok"] else "failed"
            row.ingest_error = r.get("error")
        for f in db.scalars(select(CaseFile).where(CaseFile.id.in_([fid for fid, _, _ in file_refs]))):
            if f.id in rejections and rejections[f.id].startswith("No valid"):
                f.upload_status, f.rejection_reason = "rejected", rejections[f.id]
            else:
                f.upload_status = "ingested"
                f.rejection_reason = rejections.get(f.id)
                if all(r["ok"] for r in results.values()):
                    try:
                        storage.mark_ingested(f.s3_key)
                    except Exception:  # noqa: BLE001 - only delays the clean-up
                        log.warning("could not tag ingested upload", extra={"case_id": str(case_id)})
        db.flush()
        imported = any(r["ok"] for r in results.values())
        other_files = db.scalar(
            select(CaseFile.id).where(
                CaseFile.case_id == case.id,
                CaseFile.kind.in_(["image", "document"]),
                CaseFile.upload_status == "uploaded",
            )
        )
        if imported or other_files is not None:
            svc.queue_case(db, case, None)
            return "queued"
        svc.transition(db, case, "ingest_failed", None, "no valid DICOM study could be imported")
        submitter = db.get(User, case.submitter_id)
        if submitter:
            notify.notify(
                db,
                submitter,
                "case.ingest_failed",
                f"Case {case.case_number}: upload needs attention",
                "We could not read the images. Please upload them again.",
                case_id=case.id,
                dedupe=f"ingest_failed:{case.id}:{case.updated_at}",
            )
        return "ingest_failed"


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    # Run by hand, once per case until "remaining" is 0: aws lambda invoke --payload '{"tour":"seed"}'
    if "ops" in event:  # operator commands (app/services/operator.py); the result is never logged
        from app.services import operator

        with session_scope() as db:
            result = operator.run(db, event)
        log.info("operator", extra={"op": event.get("ops"), "ok": "error" not in result})
        return result
    if event.get("tour") == "seed":
        from app.services import tour

        with session_scope() as db:
            result = tour.seed(db, event.get("key"))
        log.info("tour", extra={"result": result})
        return result
    return sqs_batch(
        event,
        lambda body: log.info(
            "ingest",
            extra={
                "case_id": body.get("case_id"),
                "result": ingest_case(uuid.UUID(str(body["case_id"])), int(body.get("_attempt", 1))),
            },
        ),
    )
