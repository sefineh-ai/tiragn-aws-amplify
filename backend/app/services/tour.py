"""Public judge tour: realistic sample cases on the live platform, readable with no sign-in.

Twelve chest CT cases (tour_data.CASES), each a full case in the database, read through the same
DICOMweb proxy as any other:
- one emergency sent at 2 a.m. in Addis Ababa, reported overnight by our radiologist in the
  United States, whose report the referring physician has not opened yet;
- one waiting in the queue, not opened by a radiologist yet (kept about 20 minutes old);
- ten reported and read over the previous ten days, by day in Ethiopia and by night in the
  United States.

Images are public research data: TCIA LIDC-IDRI (Creative Commons Attribution 3.0), one patient
per case, de-identified again on ingestion like every upload. Reports describe only the nodules
the LIDC-IDRI expert readers outlined (tour_data.py says how).

The tour accounts (one referring physician, four radiologists) are suspended in Tiragn and banned
in sign-in: nobody can sign in as them and they are never notified. Tour cases are left out of the
queue, claims, escalation, the CSV export and the admin dashboard; the tour has its own dashboard.
"""

from __future__ import annotations

import io
import logging
import secrets
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    AvailabilityWindow,
    Case,
    CaseStatusHistory,
    CaseStudy,
    Claim,
    Notification,
    RadiologistProfile,
    Report,
    User,
)
from app.services import queue, reports, signin_admin, signing, translation
from app.services.tour_data import CASES

log = logging.getLogger("tiragn.tour")

ADDIS = ZoneInfo("Africa/Addis_Ababa")
STORY = "night-emergency-ct"
WAITING = "waiting-urgent-ct"
TCIA = "https://services.cancerimagingarchive.net/nbia-api/services/v1/getImage"
ATTRIBUTION = {
    "dataset": "LIDC-IDRI, The Cancer Imaging Archive",
    "license": "Creative Commons Attribution 3.0",
    "url": "https://doi.org/10.7937/K9/TCIA.2015.LO9QL9SX",
}

# Shifts in each radiologist's own time zone. Together they cover all 24 hours in Addis Ababa:
# Ethiopia 08:00-20:00; New York 12:00-24:00, which is 20:00-08:00 in Addis Ababa.
ACCOUNTS: dict[str, dict[str, Any]] = {
    "physician": {
        "email": "tour-physician@tiragn.com.et",
        "name": "Dr. Selam Getachew",
        "role": "physician",
        "tz": "Africa/Addis_Ababa",
        "language": "am",  # writes the referral in Amharic and reads the report in Amharic
    },
    "et1": {
        "email": "tour-radiologist-et1@tiragn.com.et",
        "name": "Dr. Dawit Bekele",
        "role": "radiologist",
        "tz": "Africa/Addis_Ababa",
        "country": "ET",
        "shift": (time(8), time(16)),
    },
    "et2": {
        "email": "tour-radiologist-et2@tiragn.com.et",
        "name": "Dr. Hiwot Tadesse",
        "role": "radiologist",
        "tz": "Africa/Addis_Ababa",
        "country": "ET",
        "shift": (time(12), time(20)),
    },
    "us1": {
        "email": "tour-radiologist-us1@tiragn.com.et",
        "name": "Dr. Rachel Morgan",
        "role": "radiologist",
        "tz": "America/New_York",
        "country": "US",
        "shift": (time(12), time(20)),
    },
    "us2": {
        "email": "tour-radiologist-us2@tiragn.com.et",
        "name": "Dr. James Whitfield",
        "role": "radiologist",
        "tz": "America/New_York",
        "country": "US",
        "shift": (time(16), time(0)),
    },
}
STEPS = [("submitted", 0), ("ingesting", 1), ("queued", 3)]


def download_series(series_uid: str) -> list[bytes]:
    """Every DICOM instance of one public TCIA series."""
    with httpx.stream("GET", TCIA, params={"SeriesInstanceUID": series_uid}, timeout=180) as resp:
        resp.raise_for_status()
        buf = io.BytesIO()
        for chunk in resp.iter_bytes(1024 * 1024):
            buf.write(chunk)
    with zipfile.ZipFile(buf) as zf:
        return [zf.read(m) for m in zf.infolist() if m.filename.lower().endswith(".dcm")]


def create_account(email: str, name: str) -> str:
    """A sign-in account nobody knows the password of, banned at once."""
    sub = signin_admin.find_user(email) or signin_admin.create_user(email, secrets.token_urlsafe(32), name)
    signin_admin.ban(sub, "Judge tour account: not for sign-in")
    return sub


def tour_users(db: Session) -> dict[str, User]:
    emails = {spec["email"]: key for key, spec in ACCOUNTS.items()}
    return {emails[u.email]: u for u in db.scalars(select(User).where(User.email.in_(emails)))}


def reapprove_radiologists(db: Session) -> int:
    """Put the tour radiologists back to approved (an older license check expired them)."""
    n = 0
    for user in tour_users(db).values():
        prof = db.get(RadiologistProfile, user.id)
        if prof is not None and prof.verification_status != "approved":
            prof.verification_status = "approved"
            n += 1
    return n


def _accounts(db: Session, make_account: Callable[[str, str], str]) -> dict[str, User]:
    users = tour_users(db)
    for key, spec in ACCOUNTS.items():
        if key in users:
            continue
        user = User(
            id=uuid.uuid4(),
            auth_user_id=make_account(spec["email"], spec["name"]),
            email=spec["email"],
            full_name=spec["name"],
            role=spec["role"],
            status="suspended",
            timezone=spec["tz"],
            language=spec.get("language", "en"),
        )
        db.add(user)
        db.flush()
        if spec["role"] == "radiologist":
            db.add(
                RadiologistProfile(
                    user_id=user.id,
                    country=spec["country"],
                    subspecialties=["chest"],
                    modalities=["CT", "CR", "DX"],
                    verification_status="approved",
                    verified_at=datetime.now(UTC),
                    available_now=None,
                    escalation_opt_in=False,
                )
            )
            start, end = spec["shift"]
            for day in range(7):
                db.add(
                    AvailabilityWindow(
                        radiologist_id=user.id,
                        weekday=day,
                        start_local=start,
                        end_local=end,
                        timezone=spec["tz"],
                    )
                )
        users[key] = user
    db.flush()
    return users


def _submitted_at(spec: dict[str, Any], now: datetime) -> datetime:
    if spec["key"] == WAITING:
        return now - timedelta(minutes=23)
    hh, mm = (int(x) for x in spec["addis_time"].split(":"))
    local_now = now.astimezone(ADDIS)
    t = local_now.replace(hour=hh, minute=mm, second=0, microsecond=0) - timedelta(days=spec["days_ago"])
    while t > local_now - timedelta(hours=2):  # the story case: the latest such time, 2+ hours ago
        t -= timedelta(days=1)
    return t.astimezone(UTC)


def missing(db: Session) -> list[str]:
    done = set(db.scalars(select(Case.tour_key).where(Case.tour_key.is_not(None))))
    return [c["key"] for c in CASES if c["key"] not in done]


def seed(
    db: Session,
    key: str | None = None,
    *,
    fetch: Callable[[str], list[bytes]] = download_series,
    make_account: Callable[[str, str], str] = create_account,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create one tour case (the given one, or the next missing one). Running it again for a case
    that exists changes nothing. Returns how many are still missing."""
    from jobs.ingest import parse_instance, store_instances

    todo = missing(db)
    key = key or (todo[0] if todo else None)
    if key is None or key not in todo:
        return {"created": None, "remaining": len(todo)}
    spec = next(c for c in CASES if c["key"] == key)
    users = _accounts(db, make_account)
    physician = users["physician"]
    rad = users.get(spec["radiologist"] or "")
    now = now or datetime.now(UTC)
    start = _submitted_at(spec, now)
    reported = spec["sections"] is not None
    at = {s: start + timedelta(minutes=m) for s, m in STEPS}
    if reported:
        at["claimed"] = start + timedelta(minutes=spec["claim_after_min"])
        at["in_review"] = at["claimed"] + timedelta(minutes=1)
        at["reported"] = start + timedelta(minutes=spec["report_after_min"])

    case = Case(
        id=uuid.uuid4(),
        submitter_id=physician.id,
        referring_physician_id=physician.id,
        patient_name=f"Tour patient {spec['patient'][-4:]}",
        patient_sex="U",
        modality="CT",
        body_part="Chest",
        subspecialty="chest",
        clinical_history=spec["history"],
        clinical_question=spec["question"],
        priority=spec["priority"],
        status="reported" if reported else "queued",
        submitted_at=at["submitted"],
        queued_at=at["queued"],
        first_claimed_at=at.get("claimed"),
        reported_at=at.get("reported"),
        target_due_at=at["queued"]
        + timedelta(minutes={"emergency": 60, "urgent": 240, "routine": 1440}[spec["priority"]]),
        tour_key=key,
        created_at=start - timedelta(minutes=9),
    )
    db.add(case)
    db.flush()
    db.refresh(case)  # case_number comes from the database

    previous = "draft"
    for status, ts in sorted(at.items(), key=lambda kv: kv[1]):
        actor = rad.id if rad and status in ("claimed", "in_review", "reported") else physician.id
        db.add(
            CaseStatusHistory(
                case_id=case.id, from_status=previous, to_status=status, actor_id=actor, created_at=ts
            )
        )
        previous = status

    # Images: the same validation, de-identification and storage as any upload.
    series_of: dict[str, set[str]] = {}
    counts: dict[str, int] = {}
    stored: list[bytes] = []
    for data in fetch(spec["ct_series"]):
        study, series, clean = parse_instance(data, case.case_number, True, str(case.id))
        series_of.setdefault(study, set()).add(series)
        counts[study] = counts.get(study, 0) + 1
        stored.append(clean)
    if not stored:
        raise RuntimeError(f"tour case {key}: the series had no DICOM instances")
    store_instances(stored)
    for study, series in series_of.items():
        db.add(
            CaseStudy(
                case_id=case.id,
                study_instance_uid=study,
                series_count=len(series),
                instance_count=counts[study],
                ingest_status="imported",
            )
        )

    if reported and rad is not None:
        db.add(
            Claim(
                case_id=case.id,
                radiologist_id=rad.id,
                claimed_at=at["claimed"],
                expires_at=at["claimed"] + timedelta(minutes=60),
                released_at=at["reported"],
                release_reason="reported",
                active=False,
            )
        )
        report = Report(
            id=uuid.uuid4(),
            case_id=case.id,
            radiologist_id=rad.id,
            sections=dict(spec["sections"]),
            critical_finding=False,
            status="signed",
            created_at=at["in_review"],
        )
        signed_at = at["reported"].replace(microsecond=0)
        report.content_sha256 = reports.report_hash(report, signed_at)
        report.kms_signature, report.kms_key_id = signing.sign_digest(report.content_sha256)
        report.signed_at = signed_at
        db.add(report)
        # The referring physician's in-app notice; opened or not, as the story says.
        read_after = spec["read_after_min"]
        db.add(
            Notification(
                user_id=physician.id,
                case_id=case.id,
                channel="in_app",
                type="report.ready",
                title=f"Report ready for case {case.case_number}",
                body="Your radiology report is signed. Sign in to download it.",
                status="sent",
                sent_at=at["reported"],
                read_at=at["reported"] + timedelta(minutes=read_after) if read_after is not None else None,
                idempotency_key=f"tour:{key}",
            )
        )
        db.flush()
        queue.enqueue_pdf(db, "report", str(report.id))  # the PDF job sends nothing for tour cases
    db.flush()
    translation.for_case(db, case, texts(db, case))  # the story in both languages (FR-WEB-11)
    log.info("tour.seeded", extra={"case_id": str(case.id), "tour_key": key, "instances": len(stored)})
    return {
        "created": key,
        "case_number": case.case_number,
        "instances": len(stored),
        "remaining": len(todo) - 1,
    }


def texts(db: Session, case: Case) -> list[translation.Item]:
    """The tour texts shown in both languages: the story's Amharic referral (in English for our
    radiologists) and its signed report (in Amharic for the referring physician). The other
    tour cases are shown in English only."""
    if case.tour_key != STORY:
        return []
    Item = translation.Item
    items = [
        Item("case", case.id, "clinical_history", case.clinical_history),
        Item("case", case.id, "clinical_question", case.clinical_question),
    ]
    report = db.scalar(select(Report).where(Report.case_id == case.id, Report.status == "signed"))
    if report is not None:
        items += [Item("report", report.id, k, v) for k, v in report.sections.items() if v]
    return items


def refresh_text(db: Session) -> dict[str, int]:
    """Bring the history and question of tour cases that already exist up to tour_data, and make
    their translations. The report fingerprint covers only the report, so no signature changes."""
    spec = {c["key"]: c for c in CASES}
    cases = db.scalars(select(Case).where(Case.tour_key.in_(spec))).all()
    updated = 0
    for case in cases:
        s = spec[case.tour_key or ""]
        if (case.clinical_history, case.clinical_question) != (s["history"], s["question"]):
            case.clinical_history, case.clinical_question = s["history"], s["question"]
            updated += 1
    physician = tour_users(db).get("physician")
    if physician is not None and physician.language != "am":
        physician.language = "am"
        updated += 1
    db.flush()
    found = translation.for_cases(db, [(c, texts(db, c)) for c in cases])
    return {"updated": updated, "translated": len(found)}


def keep_waiting_fresh(db: Session, now: datetime | None = None) -> bool:
    """The waiting case should look like it arrived about 20 minutes ago whenever a judge looks.
    It has no report, so moving its times forward changes no signed record."""
    now = now or datetime.now(UTC)
    case = db.scalar(select(Case).where(Case.tour_key == WAITING, Case.status == "queued"))
    if case is None or case.submitted_at is None or case.submitted_at > now - timedelta(hours=1):
        return False
    shift = (now - timedelta(minutes=23)) - case.submitted_at
    for field in ("created_at", "submitted_at", "queued_at", "target_due_at"):
        value = getattr(case, field)
        if value is not None:
            setattr(case, field, value + shift)
    db.execute(
        update(CaseStatusHistory)
        .where(CaseStatusHistory.case_id == case.id)
        .values(created_at=CaseStatusHistory.created_at + shift)
    )
    db.flush()
    return True
