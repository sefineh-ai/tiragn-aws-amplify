"""SRS 6.4: live queue and claims (FR-Q, FR-CLM)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import Relation, load_case_for
from app.auth import client_ip, get_approved_radiologist, get_current_user
from app.db import get_session
from app.models import Case, RadiologistProfile, User
from app.schemas import ClaimOut, ReasonIn
from app.services import cases as svc
from app.services import coverage

router = APIRouter(tags=["queue"])


@router.get("/queue")
def get_queue(
    user: User = Depends(get_approved_radiologist),
    db: Session = Depends(get_session),
    modality: str | None = Query(None, max_length=5),
    priority: str | None = Query(None, max_length=20),
    subspecialty: str | None = Query(None, max_length=60),
) -> dict:
    """FR-Q-01..05: queued cases matching the radiologist, emergency first, then oldest first.
    No patient identity in queue rows (FR-SEC-01)."""
    profile = db.get(RadiologistProfile, user.id)
    me = coverage.Radiologist(
        user_id=user.id,
        country=profile.country if profile else "",
        modalities=list(profile.modalities or []) if profile else [],
        subspecialties=list(profile.subspecialties or []) if profile else [],
        available_now=None,
        escalation_opt_in=False,
    )
    stmt = select(Case).where(Case.status == "queued", Case.tour_key.is_(None))
    if modality:
        stmt = stmt.where(Case.modality == modality)
    if priority:
        stmt = stmt.where(Case.priority == priority)
    if subspecialty:
        stmt = stmt.where(Case.subspecialty == subspecialty)
    rows = [c for c in db.scalars(stmt) if coverage.matches_case(me, c.modality, c.subspecialty)]
    rows.sort(key=lambda c: (svc.PRIORITY_ORDER.get(c.priority, 9), c.queued_at or c.created_at))
    on_duty_ids = {r.user_id for r in coverage.on_duty(db)}
    return {
        "on_duty": user.id in on_duty_ids,
        "cases": svc.queue_summaries(db, rows, translate=True),
    }


@router.post("/cases/{case_id}/claim", response_model=ClaimOut, status_code=201)
def claim_case(
    case_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_approved_radiologist),
    db: Session = Depends(get_session),
) -> object:
    """FR-CLM-01: one click, atomic; 409 `case_already_claimed` for the loser."""
    return svc.claim(db, case_id, user, ip=client_ip(request))


@router.post("/cases/{case_id}/release")
def release_case(
    case_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> dict:
    """FR-CLM-03 (claiming radiologist) and FR-ADM-03 (admin)."""
    case, _ = load_case_for(
        db,
        user,
        case_id,
        allowed={Relation.CLAIMING_RADIOLOGIST, Relation.ADMIN},
        ip=client_ip(request),
        action="claim.release",
        for_update=True,
    )
    svc.release(
        db,
        case,
        user,
        body.reason,
        ip=client_ip(request),
        action="claim.released" if user.role == "radiologist" else "admin.claim_released",
    )
    return {"case_id": str(case.id), "status": case.status}
