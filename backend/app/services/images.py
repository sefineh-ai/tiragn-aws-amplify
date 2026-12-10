"""Put case images back into the image store after it lost them (operator commands).

Orthanc keeps its studies on its server's disk. If the server is replaced, the cases still point
to their studies but the store no longer has them, and the viewer shows "Study not found". This
re-imports a case from its source with the same de-identification, which gives the same study,
series and instance UIDs (jobs/ingest.py `case_uid`), so the case rows need no change:
  - judge-tour cases: the public TCIA series in tour_data.py;
  - uploaded cases: the original upload in S3, kept 7 days after import (lifecycle rule).
One case per call keeps each run inside the Lambda timeout. Logs carry case IDs only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import settings_store
from app.models import Case, CaseFile, CaseStudy
from app.services import dicomweb

log = logging.getLogger(__name__)


def _studies(db: Session) -> list[tuple[Case, list[str]]]:
    rows = db.execute(
        select(Case, CaseStudy.study_instance_uid)
        .join(CaseStudy, CaseStudy.case_id == Case.id)
        .where(CaseStudy.ingest_status == "imported")
        .order_by(Case.case_number)
    ).all()
    out: dict[Any, tuple[Case, list[str]]] = {}
    for case, uid in rows:
        out.setdefault(case.id, (case, []))[1].append(uid)
    return list(out.values())


def status(db: Session, has: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Read-only: the cases whose imported studies the image store no longer has."""
    has = has or (lambda uid: bool(dicomweb.qido_studies(uid)))
    missing = [c.case_number for c, uids in _studies(db) if not all(has(u) for u in uids)]
    return {"cases_with_images": len(_studies(db)), "missing": missing}


def _tour_instances(case: Case, fetch: Callable[[str], list[bytes]]) -> list[bytes]:
    from app.services.tour_data import CASES

    spec = next((c for c in CASES if c["key"] == case.tour_key), None)
    if spec is None:
        raise LookupError("tour case not in tour_data")
    return fetch(spec["ct_series"])


def _upload_instances(db: Session, case: Case) -> tuple[list[bytes], int]:
    from app.services import storage
    from jobs.ingest import iter_file_instances

    files = db.scalars(
        select(CaseFile).where(
            CaseFile.case_id == case.id,
            CaseFile.kind == "dicom_upload",
            CaseFile.upload_status == "ingested",
        )
    ).all()
    data, gone = [], 0
    for f in files:
        if storage.head(f.s3_key) is None:
            gone += 1
            continue
        data += [d for _name, d in iter_file_instances(f)]
    return data, gone


def restore(
    db: Session,
    case_number: str,
    *,
    fetch: Callable[[str], list[bytes]] | None = None,
    store: Callable[[list[bytes]], None] | None = None,
) -> dict[str, Any]:
    """Re-import one case's images. Only instances of the studies the case already lists are
    stored; anything else (a changed de-identification setting) is counted, not stored."""
    from jobs.ingest import parse_instance, store_instances

    case = db.scalar(select(Case).where(Case.case_number == case_number))
    if case is None:
        return {"error": "no such case"}
    wanted = set(
        db.scalars(
            select(CaseStudy.study_instance_uid).where(
                CaseStudy.case_id == case.id, CaseStudy.ingest_status == "imported"
            )
        )
    )
    if not wanted:
        return {"case_number": case_number, "stored": 0, "note": "the case has no imported study"}
    gone = 0
    if case.tour_key:
        from app.services import tour

        raw, strip = _tour_instances(case, fetch or tour.download_series), True
    else:
        raw, gone = _upload_instances(db, case)
        strip = bool(settings_store.get(db, "deidentify_on_ingest"))
    keep, other, bad = [], 0, 0
    for data in raw:
        try:
            study, _series, clean = parse_instance(data, case.case_number, strip, str(case.id))
        except Exception:  # noqa: BLE001  not DICOM: the original import skipped it too
            bad += 1
            continue
        if study in wanted:
            keep.append(clean)
        else:
            other += 1
    if keep:
        (store or store_instances)(keep)
    log.info("images.restored", extra={"case_id": str(case.id), "instances": len(keep), "other": other})
    return {
        "case_number": case_number,
        "stored": len(keep),
        "other_study": other,
        "not_dicom": bad,
        "uploads_gone": gone,
    }
