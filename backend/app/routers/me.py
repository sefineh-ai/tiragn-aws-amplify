"""SRS 6.1: own profile and first-sign-in onboarding (FR-AUTH-01, FR-AUTH-07, FR-AUTH-08)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.auth import Principal, client_ip, get_current_user, get_principal
from app.db import get_session
from app.errors import ApiError
from app.models import Claim, NotificationPreference, RadiologistProfile, User
from app.schemas import ClaimOut, MeOut, MeUpdate, OnboardingIn, PreferencesIn, RadiologistProfileOut
from app.services import demo
from app.services.notify import DEFAULT_CHANNELS

router = APIRouter(tags=["me"])


def me_out(db: Session, user: User) -> MeOut:
    out = MeOut.model_validate(user)
    out.shared = demo.is_demo(user)
    if user.role == "radiologist":
        profile = db.get(RadiologistProfile, user.id)
        out.radiologist = RadiologistProfileOut.model_validate(profile) if profile else None
    return out


@router.get("/me", response_model=MeOut)
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_session)) -> MeOut:
    return me_out(db, user)


@router.post("/me/onboarding", response_model=MeOut, status_code=201)
def onboarding(
    body: OnboardingIn,
    request: Request,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_session),
) -> MeOut:
    """Create the application profile. `admin` is not a choice here (FR-AUTH-08)."""
    if db.scalar(select(User.id).where(User.auth_user_id == principal.sub)) is not None:
        raise ApiError(409, "already_onboarded", "Your profile already exists")
    if db.scalar(select(User.id).where(func.lower(User.email) == principal.email.lower())) is not None:
        raise ApiError(409, "email_in_use", "This email already has a profile")
    user = User(
        auth_user_id=principal.sub,
        email=principal.email,
        full_name=body.full_name,
        phone=body.phone,
        role=body.role,
        timezone=body.timezone,
    )
    db.add(user)
    db.flush()
    db.refresh(user)
    audit.record(
        db,
        user.id,
        "user.onboarded",
        target_type="user",
        target_id=str(user.id),
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        details={"role": body.role},
    )
    return me_out(db, user)


@router.patch("/me", response_model=MeOut)
def update_me(
    body: MeUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_session)
) -> MeOut:
    changes = body.model_dump(exclude_unset=True)
    if set(changes) - {"language"}:  # a shared account may still pick its language (FR-WEB-10)
        demo.guard(user)
    for field, value in changes.items():
        if value is not None:
            setattr(user, field, value)
    db.flush()
    db.refresh(user)
    return me_out(db, user)


@router.get("/me/claims", response_model=list[ClaimOut])
def my_claims(user: User = Depends(get_current_user), db: Session = Depends(get_session)) -> list[Claim]:
    return list(
        db.scalars(
            select(Claim).where(Claim.radiologist_id == user.id, Claim.active).order_by(Claim.expires_at)
        )
    )


@router.get("/me/notification-preferences")
def get_preferences(user: User = Depends(get_current_user), db: Session = Depends(get_session)) -> dict:
    saved = {
        p.type: p.channels
        for p in db.scalars(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
    }
    return {"preferences": {t: saved.get(t, ch) for t, ch in DEFAULT_CHANNELS.items()}}


@router.put("/me/notification-preferences")
def put_preferences(
    body: PreferencesIn, user: User = Depends(get_current_user), db: Session = Depends(get_session)
) -> dict:
    """FR-NTF-04: channel per notification type."""
    for ntype, channels in body.preferences.items():
        if ntype not in DEFAULT_CHANNELS:
            raise ApiError(422, "validation_error", f"Unknown notification type {ntype}")
        row = db.get(NotificationPreference, (user.id, ntype))
        if row is None:
            db.add(NotificationPreference(user_id=user.id, type=ntype, channels=sorted(set(channels))))
        else:
            row.channels = sorted(set(channels))
    db.flush()
    return get_preferences(user, db)
