"""SRS 6.2: radiologist profile, licenses and availability (FR-VER-01, FR-SHF-01, FR-SHF-03)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import audit
from app.auth import client_ip, require_roles
from app.db import get_session
from app.errors import ApiError
from app.models import AvailabilityWindow, License, RadiologistProfile, UnavailableDate, User
from app.schemas import (
    AvailabilityIn,
    AvailableNowIn,
    LicenseIn,
    LicenseOut,
    RadiologistProfileIn,
    RadiologistProfileOut,
)
from app.services import demo, licenses, notify, storage

router = APIRouter(prefix="/radiologists/me", tags=["radiologists"])
Radiologist = Depends(require_roles("radiologist"))


@router.get("/profile", response_model=RadiologistProfileOut | None)
def get_profile(user: User = Radiologist, db: Session = Depends(get_session)) -> RadiologistProfile | None:
    return db.get(RadiologistProfile, user.id)


@router.put("/profile", response_model=RadiologistProfileOut)
def put_profile(
    body: RadiologistProfileIn, user: User = Radiologist, db: Session = Depends(get_session)
) -> RadiologistProfile:
    demo.guard(user)
    profile = db.get(RadiologistProfile, user.id)
    if profile is None:
        profile = RadiologistProfile(user_id=user.id, **body.model_dump())
        db.add(profile)
    else:
        for k, v in body.model_dump().items():
            setattr(profile, k, v)
    db.flush()
    db.refresh(profile)
    return profile


@router.get("/licenses", response_model=list[LicenseOut])
def list_licenses(user: User = Radiologist, db: Session = Depends(get_session)) -> list[LicenseOut]:
    rows = db.scalars(
        select(License).where(License.radiologist_id == user.id).order_by(License.created_at.desc())
    )
    return [
        # The key is set before the browser uploads, so ask S3 whether the scan actually arrived.
        LicenseOut.model_validate(r).model_copy(update={"has_document": licenses.has_document(r)})
        for r in rows
    ]


@router.post("/licenses", status_code=201)
def add_license(
    body: LicenseIn, request: Request, user: User = Radiologist, db: Session = Depends(get_session)
) -> dict:
    """FR-VER-01: details now, the scan uploads straight to S3 with a presigned PUT."""
    demo.guard(user)
    profile = db.get(RadiologistProfile, user.id)
    if profile is None:
        raise ApiError(409, "profile_required", "Save your profile before adding documents")
    if body.expires_on is not None and body.expires_on < datetime.now(UTC).date():
        raise ApiError(422, "license_expired", "This document has already expired. Add a current one.")
    if profile.verification_status == "rejected" or (
        body.kind == "license" and profile.verification_status == "expired"
    ):
        # FR-VER-03: back to the administrators' review list; access waits for their approval.
        profile.verification_status, profile.rejection_reason = "pending", None
    lic = License(
        radiologist_id=user.id,
        kind=body.kind,
        title=body.title,
        license_number=body.license_number,
        issuing_authority=body.issuing_authority,
        country=body.country,
        expires_on=body.expires_on,
    )
    db.add(lic)
    db.flush()
    ext = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}[body.content_type]
    lic.document_s3_key = f"licenses/{user.id}/{lic.kind}-{lic.id}.{ext}"
    audit.record(
        db, user.id, "license.submitted", target_type="license", target_id=str(lic.id), ip=client_ip(request)
    )
    # FR-ADM-01: every administrator hears that a document is waiting for review.
    what = {"license": "a practising license", "cv": "a CV", "qualification": "a qualification"}[lic.kind]
    notify.notify_admins(
        db,
        "radiologist.pending",
        "Radiologist documents to review",
        f"{user.full_name} submitted {what} and is waiting for review. Open Radiologists to check it.",
        dedupe=f"pending:{lic.id}",
    )
    return {
        "license_id": str(lic.id),
        "upload_url": storage.presign_put(lic.document_s3_key, body.content_type),
        "content_type": body.content_type,
    }


@router.get("/availability")
def get_availability(user: User = Radiologist, db: Session = Depends(get_session)) -> dict:
    windows = db.scalars(
        select(AvailabilityWindow)
        .where(AvailabilityWindow.radiologist_id == user.id)
        .order_by(AvailabilityWindow.weekday, AvailabilityWindow.start_local)
    ).all()
    unavailable = db.scalars(
        select(UnavailableDate)
        .where(UnavailableDate.radiologist_id == user.id)
        .order_by(UnavailableDate.date_from)
    ).all()
    return {
        "timezone": windows[0].timezone if windows else user.timezone,
        "windows": [
            {
                "weekday": w.weekday,
                "start_local": w.start_local.strftime("%H:%M"),
                "end_local": w.end_local.strftime("%H:%M"),
            }
            for w in windows
        ],
        "unavailable": [
            {"date_from": u.date_from.isoformat(), "date_to": u.date_to.isoformat()} for u in unavailable
        ],
    }


@router.put("/availability")
def put_availability(
    body: AvailabilityIn, user: User = Radiologist, db: Session = Depends(get_session)
) -> dict:
    """FR-SHF-01: replace the weekly schedule and unavailable dates in one go."""
    demo.guard(user)
    db.execute(delete(AvailabilityWindow).where(AvailabilityWindow.radiologist_id == user.id))
    db.execute(delete(UnavailableDate).where(UnavailableDate.radiologist_id == user.id))
    for w in body.windows:
        db.add(
            AvailabilityWindow(
                id=uuid.uuid4(),
                radiologist_id=user.id,
                weekday=w.weekday,
                start_local=w.start_local,
                end_local=w.end_local,
                timezone=body.timezone,
            )
        )
    for u in body.unavailable:
        db.add(
            UnavailableDate(id=uuid.uuid4(), radiologist_id=user.id, date_from=u.date_from, date_to=u.date_to)
        )
    db.flush()
    return get_availability(user, db)


@router.post("/available-now", response_model=RadiologistProfileOut)
def available_now(
    body: AvailableNowIn, user: User = Radiologist, db: Session = Depends(get_session)
) -> RadiologistProfile:
    """FR-SHF-03: on/off override, or null to follow the schedule."""
    profile = db.get(RadiologistProfile, user.id)
    if profile is None:
        raise ApiError(409, "profile_required", "Save your profile first")
    profile.available_now = body.available
    audit.record(
        db,
        user.id,
        "radiologist.available_now",
        target_type="user",
        target_id=str(user.id),
        details={"available": body.available},
    )
    db.flush()
    return profile
