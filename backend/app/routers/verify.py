"""Public report verification (FR-RPT-06): the QR code on every signed PDF opens
/verify/<report ID>. It shows whether the report is genuine and unchanged, and who signed it
when, without any patient information and without sign-in.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.models import Addendum, Case, Report, User
from app.services import reports

router = APIRouter(tags=["verify"])


@router.get("/verify/{code}")
def verify_report(code: str, db: Session = Depends(get_session)) -> dict[str, Any]:
    prefix = reports.parse_report_code(code)
    report = (
        db.scalars(
            select(Report)
            .where(Report.status == "signed", cast(Report.id, String).like(f"{prefix}%"))
            .limit(2)
        ).all()
        if prefix
        else []
    )
    if len(report) != 1:
        raise ApiError(404, "not_found", "No signed report has this ID")
    r = report[0]
    case = db.get(Case, r.case_id)
    rad = db.get(User, r.radiologist_id)
    addenda = db.scalar(select(func.count()).select_from(Addendum).where(Addendum.report_id == r.id)) or 0
    return {
        "report_id": reports.report_code(r.id),
        "valid": reports.verify(r),
        "case_number": case.case_number if case else None,
        "examination": f"{case.modality} {case.body_part}" if case else None,
        "signed_by": rad.full_name if rad else None,
        "signed_at": r.signed_at.isoformat() if r.signed_at else None,
        "sha256": r.content_sha256,
        "addenda": addenda,
    }
