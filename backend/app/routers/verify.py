"""Public report verification (FR-RPT-06): the QR code on every signed PDF opens
/verify/<report ID>. It shows whether the report is genuine and unchanged, and who signed it
when, without any patient information and without sign-in.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.models import Addendum, Case, Report, User
from app.services import reports, signing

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
    adds = db.scalars(select(Addendum).where(Addendum.report_id == r.id)).all()
    hash_ok = reports.verify(r) and all(reports.verify_addendum(a) for a in adds)
    # The KMS signature over each fingerprint, checked with the public key (None: signed before
    # report signatures existed, or no key in this environment).
    sig = signing.verify(r.content_sha256 or "", r.kms_signature, r.kms_key_id)
    add_sigs = [signing.verify(a.content_sha256, a.kms_signature, a.kms_key_id) for a in adds]
    sig_ok = sig is not False and all(s is not False for s in add_sigs)
    return {
        "report_id": reports.report_code(r.id),
        "valid": hash_ok and sig_ok,
        "signature": None
        if sig is None
        else {
            "valid": sig_ok,
            "algorithm": "ECDSA P-256 with SHA-256",
            "key": "AWS KMS",
            "value": r.kms_signature,
        },
        "case_number": case.case_number if case else None,
        "examination": f"{case.modality} {case.body_part}" if case else None,
        "signed_by": rad.full_name if rad else None,
        "signed_at": r.signed_at.isoformat() if r.signed_at else None,
        "sha256": r.content_sha256,
        "addenda": len(adds),
    }


@router.get("/verify-key", response_class=PlainTextResponse)
def public_key() -> str:
    """The public half of the KMS key that signs reports (PEM), so anyone can check a signature
    without Tiragn: openssl dgst -sha256 -verify key.pem -signature sig.der canonical.json."""
    kid = signing.key_id()
    if not kid:
        raise ApiError(404, "not_found", "Report signing is not configured in this environment")
    return signing.public_key_pem(kid)
