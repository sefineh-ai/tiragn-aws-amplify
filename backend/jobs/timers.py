"""EventBridge Scheduler target (FR-CLM-04, FR-SHF-04, FR-VER-04; AC-04, AC-07).

Events:
- {"timer": "escalation", "case_id": ...}   one-time, at queued_at + threshold (exact minute)
- {"timer": "claim", "claim_id": ...}       one-time, at the claim's expiry
- {"timer": "sweep"}                        recurring safety net for missed timers
- {"timer": "license_check"}                daily: suspend expired licenses, warn 30 days ahead
- {"timer": "coverage_check"}               daily: warn administrators about uncovered hours ahead
Every action re-checks the database, so late or repeated firings do nothing harmful.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app import audit
from app.config import get_settings
from app.db import session_scope
from app.logging import configure_logging
from app.models import License, RadiologistProfile, User
from app.services import cases as svc
from app.services import coverage, demo, licenses, notify, tour

configure_logging()
log = logging.getLogger("tiragn.timers")


def license_check(today: date | None = None) -> dict[str, int]:
    today = today or datetime.now(UTC).date()
    expired = warned = 0
    tour_emails = {spec["email"] for spec in tour.ACCOUNTS.values()}
    with session_scope() as db:
        for profile in db.scalars(
            select(RadiologistProfile).where(RadiologistProfile.verification_status == "approved")
        ):
            user = db.get(User, profile.user_id)
            if user is not None and user.email in tour_emails:
                continue  # judge-tour radiologists are sample accounts with no license document
            valid = licenses.valid(db, profile.user_id, today)
            if valid is None and user is not None:  # FR-VER-04: suspend access automatically
                profile.verification_status = "expired"
                audit.record(
                    db, None, "radiologist.license_expired", target_type="user", target_id=str(user.id)
                )
                notify.notify(
                    db,
                    user,
                    "license.expiring",
                    "Your license has expired",
                    "Queue access is paused until an administrator approves a renewed license.",
                    dedupe=f"license_expired:{user.id}:{today}",
                )
                expired += 1
        soon = today + timedelta(days=30)
        for lic in db.scalars(
            select(License).where(
                License.kind == "license",
                License.expires_on <= soon,
                License.expires_on >= today,
                License.expiry_notified_at.is_(None),
            )
        ):
            user = db.get(User, lic.radiologist_id)
            if user:
                notify.notify(
                    db,
                    user,
                    "license.expiring",
                    "Your license expires soon",
                    f"License {lic.license_number} expires on {lic.expires_on.isoformat()}. "
                    "Upload the renewed license to keep queue access.",
                    dedupe=f"license_warn:{lic.id}",
                )
                lic.expiry_notified_at = datetime.now(UTC)
                warned += 1
    return {"expired": expired, "warned": warned}


COVERAGE_DAYS_AHEAD = 7


def coverage_check(today: date | None = None) -> dict[str, int]:
    """FR-SHF-06: every evening, tell the administrators about any hour in the next seven days
    (Ethiopian time) with no radiologist on duty, while there is still time to fill it."""
    tz = get_settings().clinical_timezone
    today = today or datetime.now(UTC).astimezone(ZoneInfo(tz)).date()
    with session_scope() as db:
        gaps = coverage.gaps_ahead(db, today + timedelta(days=1), COVERAGE_DAYS_AHEAD, tz)
        if not gaps:
            return {"days_with_gaps": 0, "admins": 0}
        hours = sum(b - a for _, ranges in gaps for a, b in ranges)
        body = (
            f"{hours} hour{'s' if hours != 1 else ''} in the next {COVERAGE_DAYS_AHEAD} days "
            "have no radiologist on duty (Addis Ababa time):\n"
            + coverage.describe_gaps(gaps)
            + "\nAsk our radiologists to add these hours to their schedules."
        )
        admins = db.scalars(select(User).where(User.role == "admin", User.status == "active")).all()
        for admin in admins:
            notify.notify(
                db,
                admin,
                "coverage.gap",
                "Hours with nobody on duty this week",
                body,
                dedupe=f"coverage_gap:{today.isoformat()}",
            )
    return {"days_with_gaps": len(gaps), "admins": len(admins)}


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    timer = event.get("timer")
    if timer == "escalation":
        with session_scope() as db:
            esc = svc.escalate(db, uuid.UUID(str(event["case_id"])))
        result: Any = {"escalated": esc is not None}
    elif timer == "claim":
        with session_scope() as db:
            result = {"expired": svc.expire_claim(db, uuid.UUID(str(event["claim_id"])))}
    elif timer == "license_check":
        result = license_check()
    elif timer == "coverage_check":
        result = coverage_check()
    else:
        with session_scope() as db:
            result = svc.sweep_timers(db)
            reset = demo.reset_two_factor(db)
            if reset:  # only when a shared account had two-factor turned on (or the reset failed)
                result["demo_two_factor_reset"] = reset
    log.info(
        "timer",
        extra={
            "timer": timer or "sweep",
            "result": result,
            "case_id": event.get("case_id"),
            "claim_id": event.get("claim_id"),
        },
    )
    return result
