"""Per-case access rule (FR-SEC-01, FR-SEC-02, AC-08).

A user may access a case only if they are its submitter, its referring physician, the
radiologist holding the active claim, the radiologist who signed its report, or an
administrator. Every denial is written to the audit log.
"""

from __future__ import annotations

import uuid
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.errors import forbidden, not_found
from app.models import Case, Claim, Report, User


class Relation(StrEnum):
    SUBMITTER = "submitter"
    REFERRING_PHYSICIAN = "referring_physician"
    CLAIMING_RADIOLOGIST = "claiming_radiologist"
    REPORTING_RADIOLOGIST = "reporting_radiologist"
    ADMIN = "admin"


def relations(db: Session, user: User, case: Case) -> set[Relation]:
    out: set[Relation] = set()
    if user.role == "admin":
        out.add(Relation.ADMIN)
    if case.submitter_id == user.id:
        out.add(Relation.SUBMITTER)
    if case.referring_physician_id == user.id:
        out.add(Relation.REFERRING_PHYSICIAN)
    if user.role == "radiologist":
        claim = db.scalar(
            select(Claim.id).where(Claim.case_id == case.id, Claim.active, Claim.radiologist_id == user.id)
        )
        if claim is not None:
            out.add(Relation.CLAIMING_RADIOLOGIST)
        signed = db.scalar(
            select(Report.id).where(
                Report.case_id == case.id, Report.radiologist_id == user.id, Report.status == "signed"
            )
        )
        if signed is not None:
            out.add(Relation.REPORTING_RADIOLOGIST)
    return out


def can_access(db: Session, user: User, case: Case) -> bool:
    return bool(relations(db, user, case))


def load_case_for(
    db: Session,
    user: User,
    case_id: uuid.UUID,
    *,
    allowed: set[Relation] | None = None,
    ip: str | None = None,
    action: str = "case.access",
    for_update: bool = False,
) -> tuple[Case, set[Relation]]:
    """Load a case and enforce the access rule. Unknown and forbidden cases look the same
    from outside (both are audited), so case ids cannot be probed."""
    stmt = select(Case).where(Case.id == case_id)
    if for_update:
        stmt = stmt.with_for_update()
    case = db.scalar(stmt)
    if case is None:
        audit.record(
            db,
            user.id,
            "access.denied",
            target_type="case",
            target_id=str(case_id),
            ip=ip,
            details={"reason": "not_found", "attempted": action},
        )
        db.commit()  # keep the audit row although the request fails
        raise not_found("Case")
    rel = relations(db, user, case)
    if not rel or (allowed is not None and not (rel & allowed)):
        audit.record(
            db,
            user.id,
            "access.denied",
            case_id=case.id,
            target_type="case",
            target_id=str(case.id),
            ip=ip,
            details={"attempted": action},
        )
        # Commit the audit row even though the request fails (FR-AUD-01, AC-08).
        db.commit()
        raise forbidden()
    return case, rel
