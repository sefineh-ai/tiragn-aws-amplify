"""Shared demo accounts for judges: one administrator, one radiologist, one referring physician.

They sign in like everyone else and see the real platform. Because several people share each
account, nothing one person does may lock the others out: these accounts cannot change their
password, two-factor sign-in or profile, and the administrator cannot create or suspend users,
change platform settings or edit report templates (`guard`). An operator restores them with
`{"ops": "demo_accounts", "password": ...}` (idempotent: it creates what is missing, resets the
password and re-approves the radiologist).
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import ApiError
from app.models import AvailabilityWindow, License, RadiologistProfile, User
from app.services import signin_admin, storage

ACCOUNTS: dict[str, dict[str, Any]] = {
    "admin": {
        "email": "demo-admin@tiragn.com.et",
        "name": "Meron Alemu",
        "role": "admin",
        "tz": "Africa/Addis_Ababa",
    },
    "radiologist": {
        "email": "demo-radiologist@tiragn.com.et",
        "name": "Dr. Yonas Haile",
        "role": "radiologist",
        "tz": "Africa/Addis_Ababa",
        "country": "ET",
        "shift": (time(8), time(20)),
    },
    "physician": {
        "email": "demo-physician@tiragn.com.et",
        "name": "Dr. Liya Mengistu",
        "role": "physician",
        "tz": "Africa/Addis_Ababa",
    },
}
EMAILS = frozenset(spec["email"] for spec in ACCOUNTS.values())

# Accounts for the end-to-end browser test (frontend/e2e), so that its cases never land in the
# judges' demo accounts. Preview only. The radiologist has no shifts: claiming needs none, and
# without them it never counts toward coverage or receives queue and escalation alerts.
TEST_ACCOUNTS: dict[str, dict[str, Any]] = {
    "radiologist": {
        "email": "e2e-radiologist@tiragn.com.et",
        "name": "Test Radiologist",
        "role": "radiologist",
        "tz": "Africa/Addis_Ababa",
        "country": "ET",
    },
    "physician": {
        "email": "e2e-physician@tiragn.com.et",
        "name": "Test Physician",
        "role": "physician",
        "tz": "Africa/Addis_Ababa",
    },
}

# The demo video's story accounts, as in the article: a referring physician in Addis Ababa who uses
# Tiragn in Amharic, and our radiologist reading from New York through the Ethiopian night
# (noon to midnight in New York is 20:00 to 08:00 in Addis Ababa in winter), so the Emergency alert
# reaches her screen. Preview only; the physician's phone is passed to the command, never stored here.
VIDEO_ACCOUNTS: dict[str, dict[str, Any]] = {
    "radiologist": {
        "email": "video-radiologist@tiragn.com.et",
        "name": "Dr. Rachel Morgan",
        "role": "radiologist",
        "tz": "America/New_York",
        "country": "US",
        "shift": (time(12), time(0)),
        "license": {
            "number": "NYSED-RAD-SAMPLE",
            "authority": "New York State Education Department",
            "country": "US",
        },
    },
    "physician": {
        "email": "video-physician@tiragn.com.et",
        "name": "Dr. Selam Getachew",
        "role": "physician",
        "tz": "Africa/Addis_Ababa",
        "language": "am",
    },
}
_ET_LICENSE = {"number": "EMOH-RAD-SAMPLE", "authority": "Ethiopian Ministry of Health", "country": "ET"}


def is_demo(user: User) -> bool:
    return user.email.lower() in EMAILS


def sample_emails() -> frozenset[str]:
    """Every account Tiragn seeds itself: the judges' demo accounts, the end-to-end test's, the
    demo video's and the tour's. Their addresses have no inbox, so they never get email."""
    from app.services import tour  # tour imports services that import this module

    specs = [*ACCOUNTS.values(), *TEST_ACCOUNTS.values(), *VIDEO_ACCOUNTS.values(), *tour.ACCOUNTS.values()]
    return frozenset(spec["email"].lower() for spec in specs)


def is_sample(user: User) -> bool:
    return user.email.lower() in sample_emails()


HIDDEN = "Hidden on the shared account"


def redact_for(viewer: User, user: User) -> dict[str, Any] | None:
    """What the shared administrator may not see about a real person: its password is public, so
    a real account's email and phone are hidden from it (None: nothing to hide)."""
    if not is_demo(viewer) or is_sample(user):
        return None
    return {"email": HIDDEN, "phone": None}


def guard(user: User) -> None:
    """Refuse a change that would affect the other people sharing this account."""
    if is_demo(user):
        raise ApiError(
            403,
            "shared_account",
            "This account is shared, so this change is turned off. Create your own account to try it.",
        )


def reset_two_factor(db: Session) -> int:
    """Turn two-factor sign-in off again on any shared account where someone turned it on.

    The app hides the setting for these accounts, but the sign-in service's own route can still
    turn it on, which would lock everyone else out. The sweep calls this every 5 minutes, so a
    lock-out lasts minutes at most. Returns how many accounts were reset, or -1 if the sign-in
    service could not be asked."""
    if not signin_admin.enabled():
        return 0
    n = 0
    for sub in db.scalars(select(User.auth_user_id).where(func.lower(User.email).in_(EMAILS))):
        if signin_admin.two_factor_enabled(sub) is not True:
            continue
        if not signin_admin.turn_off_two_factor(sub):
            return -1
        n += 1
    return n


def _pdf(lines: list[str]) -> bytes:
    """A one-page PDF with a few lines of Helvetica text (no dependencies)."""
    text = (
        "BT /F1 14 Tf 72 760 Td 20 TL "
        + " ".join(
            "(" + s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for s in lines
        )
        + " ET"
    )
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def _document(db: Session, user: User, kind: str, title: str, lines: list[str], **fields: Any) -> None:
    lic = db.scalars(select(License).where(License.radiologist_id == user.id, License.kind == kind)).first()
    if lic is None:
        lic = License(id=uuid.uuid4(), radiologist_id=user.id, kind=kind, title=title, **fields)
        db.add(lic)
    for k, v in fields.items():
        setattr(lic, k, v)
    key = lic.document_s3_key or f"licenses/{user.id}/{kind}-{lic.id}.pdf"
    lic.document_s3_key = key
    if storage.head(key) is None:
        storage.put_bytes(key, _pdf(lines), "application/pdf")
    lic.verified_at = lic.verified_at or datetime.now(UTC)
    lic.declined_at = lic.declined_reason = None


def _radiologist(db: Session, user: User, spec: dict[str, Any]) -> None:
    prof = db.get(RadiologistProfile, user.id)
    if prof is None:
        prof = RadiologistProfile(user_id=user.id, country=spec["country"], escalation_opt_in=False)
        db.add(prof)
    prof.subspecialties, prof.modalities = [], []  # empty means every modality and subspecialty
    prof.verification_status, prof.rejection_reason = "approved", None
    prof.verified_at = prof.verified_at or datetime.now(UTC)
    if "shift" in spec and not db.scalar(
        select(AvailabilityWindow.id).where(AvailabilityWindow.radiologist_id == user.id)
    ):
        start, end = spec["shift"]
        for day in range(7):
            db.add(
                AvailabilityWindow(
                    radiologist_id=user.id, weekday=day, start_local=start, end_local=end, timezone=spec["tz"]
                )
            )
    name, lic = spec["name"], spec.get("license", _ET_LICENSE)
    _document(
        db,
        user,
        "license",
        "Practicing license",
        ["Sample practicing license", name, lic["authority"]],
        license_number=lic["number"],
        issuing_authority=lic["authority"],
        country=lic["country"],
        expires_on=date(2028, 12, 31),
    )
    _document(db, user, "cv", "Curriculum vitae", ["Sample curriculum vitae", name, "Radiologist"])


def ensure(db: Session, password: str) -> dict[str, Any]:
    """Create any missing demo account, reset every password, re-approve the radiologist."""
    if len(password) < 12:  # FR-SEC-15
        return {"error": "the password must have at least 12 characters"}
    return {"accounts": _ensure(db, password, ACCOUNTS), "two_factor_reset": reset_two_factor(db)}


def ensure_test_accounts(db: Session, password: str) -> dict[str, Any]:
    """The end-to-end test's own accounts (TEST_ACCOUNTS), never in production."""
    if get_settings().environment == "production":
        return {"error": "test accounts are for preview only"}
    if len(password) < 12:  # FR-SEC-15
        return {"error": "the password must have at least 12 characters"}
    return {"accounts": _ensure(db, password, TEST_ACCOUNTS)}


def ensure_video_accounts(db: Session, password: str, phone: str | None = None) -> dict[str, Any]:
    """The demo video's story accounts (VIDEO_ACCOUNTS), never in production. `phone` (E.164)
    goes on the physician, so the signed report's text message reaches a real phone."""
    if get_settings().environment == "production":
        return {"error": "video accounts are for preview only"}
    if len(password) < 12:  # FR-SEC-15
        return {"error": "the password must have at least 12 characters"}
    if phone and not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        return {"error": "the phone number must be in international format, such as +251911234567"}
    done = _ensure(db, password, VIDEO_ACCOUNTS)
    if phone:
        email = VIDEO_ACCOUNTS["physician"]["email"]
        physician = db.scalars(select(User).where(func.lower(User.email) == email)).one()
        physician.phone = phone
    return {"accounts": done, "physician_phone_set": bool(phone)}


def _ensure(db: Session, password: str, accounts: dict[str, dict[str, Any]]) -> list[str]:
    done = []
    for spec in accounts.values():
        email = spec["email"]
        user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
        sub = user.auth_user_id if user else signin_admin.find_user(email)
        if sub is None:
            sub = signin_admin.create_user(email, password, spec["name"])
        else:
            signin_admin.set_password(sub, password)
            signin_admin.unban(sub)
        if user is None:
            user = User(
                id=uuid.uuid4(),
                auth_user_id=sub,
                email=email,
                full_name=spec["name"],
                role=spec["role"],
                status="active",
                timezone=spec["tz"],
            )
            db.add(user)
            db.flush()
        user.full_name, user.status, user.timezone = spec["name"], "active", spec["tz"]
        if "language" in spec:
            user.language = spec["language"]
        signin_admin.verify_email(sub)
        if spec["role"] == "radiologist":
            _radiologist(db, user, spec)
        done.append(email)
    db.flush()
    return done
