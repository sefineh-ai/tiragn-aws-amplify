"""FR-VER-01 / FR-VER-02 / FR-VER-04: which credentials count.

A radiologist submits a practising license, a CV and, if they like, qualifications (a degree,
a specialty certificate, an MSc, a PhD). An administrator checks each one. Only a verified,
unexpired practising license gives access; approval also needs a CV on file. Anything added
later, for example a renewal, waits for an administrator like the first one did.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import License
from app.services import storage


def valid(db: Session, user_id: uuid.UUID, today: date | None = None) -> License | None:
    """The verified, unexpired practising license that gives access, if there is one."""
    today = today or date.today()
    return db.scalars(
        select(License).where(
            License.radiologist_id == user_id,
            License.kind == "license",
            License.verified_at.is_not(None),
            License.expires_on >= today,
        )
    ).first()


def awaiting_review(
    db: Session, user_id: uuid.UUID, today: date | None = None, *, kind: str | None = None
) -> list[License]:
    """Unexpired documents an administrator has neither verified nor declined yet."""
    today = today or date.today()
    stmt = select(License).where(
        License.radiologist_id == user_id,
        License.verified_at.is_(None),
        License.declined_at.is_(None),
        or_(License.expires_on.is_(None), License.expires_on >= today),
    )
    if kind:
        stmt = stmt.where(License.kind == kind)
    return list(db.scalars(stmt))


def verified_ids(db: Session, today: date | None = None) -> set[uuid.UUID]:
    """Radiologists holding a verified, unexpired practising license (for eligibility lists)."""
    today = today or date.today()
    return set(
        db.scalars(
            select(License.radiologist_id).where(
                License.kind == "license", License.verified_at.is_not(None), License.expires_on >= today
            )
        ).all()
    )


def has_cv(db: Session, user_id: uuid.UUID) -> bool:
    """A CV an administrator has verified (approval verifies the one just uploaded)."""
    return (
        db.scalar(
            select(License.id).where(
                License.radiologist_id == user_id, License.kind == "cv", License.verified_at.is_not(None)
            )
        )
        is not None
    )


def has_document(lic: License) -> bool:
    return bool(lic.document_s3_key) and storage.head(lic.document_s3_key) is not None


def verify(db: Session, user_id: uuid.UUID, admin_id: uuid.UUID) -> int:
    """Mark every waiting document whose scan was uploaded as verified."""
    ts = datetime.now(UTC)
    count = 0
    for lic in awaiting_review(db, user_id):
        if has_document(lic):
            lic.verified_at, lic.verified_by = ts, admin_id
            count += 1
    return count


def decline(db: Session, user_id: uuid.UUID, reason: str) -> int:
    """Decline every document still waiting for review, so it never counts and leaves the list."""
    ts = datetime.now(UTC)
    pending = awaiting_review(db, user_id)
    for lic in pending:
        lic.declined_at, lic.declined_reason = ts, reason
    return len(pending)
