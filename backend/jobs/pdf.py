"""PDF generation and report delivery (FR-RPT-06, FR-NTF-01, FR-NTF-03; AC-05, AC-09).

Runs in the Lambda container image that has WeasyPrint. Idempotent: an existing PDF is not
regenerated (judge-tour reports can be redrawn on request), and notifications carry a dedupe key.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app import settings_store
from app.db import session_scope
from app.models import Addendum, Case, RadiologistProfile, Report, User
from app.services import notify, reports, storage, translation
from app.services.pdf import ReportDoc, render
from jobs.common import sqs_batch

log = logging.getLogger("tiragn.pdf")
SECTION_TITLES = {
    "clinical_information": "Clinical information",
    "technique": "Technique",
    "comparison": "Comparison",
    "findings": "Findings",
    "impression": "Impression",
    "recommendations": "Recommendations",
}


def _local(ts: datetime, tz: str) -> str:
    return ts.astimezone(ZoneInfo(tz)).strftime("%d %b %Y %H:%M %Z")


def build_doc(db, report: Report, case: Case, viewer_tz: str) -> ReportDoc:  # noqa: ANN001
    rad = db.get(User, report.radiologist_id)
    prof = db.get(RadiologistProfile, report.radiologist_id)
    facility = settings_store.get(db, "facility")
    creds = "Radiologist" + (f", {'Ethiopia' if prof.country == 'ET' else 'United States'}" if prof else "")
    if prof and prof.subspecialties:
        creds += f" ({', '.join(prof.subspecialties)})"
    adds = db.scalars(
        select(Addendum).where(Addendum.report_id == report.id).order_by(Addendum.signed_at)
    ).all()
    return ReportDoc(
        facility_name=facility.get("name", "Tiragn"),
        facility_address=facility.get("address", ""),
        case_number=case.case_number,
        patient_name=case.patient_name,
        patient_sex=case.patient_sex,
        patient_dob=case.patient_dob.isoformat() if case.patient_dob else "Unknown",
        modality=case.modality,
        body_part=case.body_part,
        priority=case.priority.title(),
        sections=[(SECTION_TITLES[k], report.sections.get(k, "")) for k in reports.SECTION_KEYS],
        critical=report.critical_finding,
        radiologist_name=rad.full_name if rad else "",
        radiologist_credentials=creds,
        radiologist_verified=bool(prof and prof.verification_status == "approved"),  # FR-VER-05
        signed_at_local=_local(report.signed_at, viewer_tz) if report.signed_at else "",
        content_sha256=report.content_sha256 or "",
        addenda=[
            (_local(a.signed_at, viewer_tz), (db.get(User, a.radiologist_id) or rad).full_name, a.text)
            for a in adds
        ],
        report_code=reports.report_code(report.id),
        verify_url=reports.verify_url(report.id),
        amharic=_amharic(db, report, case),
    )


def _amharic(db, report: Report, case: Case) -> dict[str, str]:  # noqa: ANN001
    """FR-WEB-11: the report's sections in Amharic, keyed by section title, when the patient or
    referring physician uses Tiragn in Amharic (otherwise empty). A translation that cannot be made
    in time leaves the PDF in English only; it is never a reason to fail the PDF."""
    items = [
        translation.Item("report", report.id, k, v) for k, v in report.sections.items() if v and v.strip()
    ]
    try:
        found = translation.for_case(db, case, items)
    except Exception:  # noqa: BLE001
        log.warning("pdf.translation_failed", extra={"case_id": str(case.id)})
        return {}
    return {
        SECTION_TITLES[k[2]]: v["text"]
        for k, v in found.items()
        if k[0] == "report" and v["lang"] == "am" and k[2] in SECTION_TITLES
    }


def recipients(db, case: Case) -> list[User]:  # noqa: ANN001
    ids = {case.submitter_id}
    if case.referring_physician_id:
        ids.add(case.referring_physician_id)
    return [u for u in (db.get(User, i) for i in ids) if u is not None]


def process(body: dict[str, Any]) -> str:
    kind = body.get("kind")
    report_id = uuid.UUID(str(body["report_id"]))
    with session_scope() as db:
        report = db.get(Report, report_id)
        if report is None or report.status != "signed":
            return "skipped"
        case = db.get(Case, report.case_id)
        assert case is not None
        submitter = db.get(User, case.submitter_id)
        tz = submitter.timezone if submitter else "UTC"
        if kind == "addendum":
            add_id = uuid.UUID(str(body["addendum_id"]))
            add = db.get(Addendum, add_id)
            if add is None:
                return "skipped"
            if not add.pdf_s3_key:
                key = reports.addendum_pdf_key(report, add.id)
                doc = build_doc(db, report, case, tz)
                doc.title = "Radiology report with addendum"
                storage.put_bytes(key, render(doc), "application/pdf")
                add.pdf_s3_key = key
            for user in recipients(db, case):
                notify.notify(
                    db,
                    user,
                    "addendum.ready",
                    f"Addendum to report {case.case_number}",
                    "Our radiologist added an addendum to your report.",
                    case_id=case.id,
                    dedupe=f"addendum:{add.id}",
                )
            return "addendum"
        # A signed PDF is never redrawn, except a judge-tour report when the layout changes
        # (operator command `tour_pdfs`); real reports keep the PDF their recipients received.
        redraw = bool(body.get("redraw")) and case.tour_key is not None
        if not report.pdf_s3_key or redraw:
            key = reports.pdf_key(report)
            storage.put_bytes(key, render(build_doc(db, report, case, tz)), "application/pdf")
            report.pdf_s3_key = key
        # Judge-tour cases belong to tour accounts that nobody can sign in to: no email or SMS.
        for user in recipients(db, case) if case.tour_key is None else []:
            notify.notify(
                db,
                user,
                "report.ready",
                f"Report ready for case {case.case_number}",
                "Your radiology report is signed. Sign in to download it.",
                case_id=case.id,
                dedupe=f"report:{report.id}",
            )
            if report.critical_finding:  # FR-NTF-03: extra SMS marked critical
                notify.notify(
                    db,
                    user,
                    "report.critical",
                    f"CRITICAL result for case {case.case_number}",
                    "Our radiologist flagged a critical finding. Please review the report now.",
                    case_id=case.id,
                    dedupe=f"critical:{report.id}",
                )
        return "report"


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return sqs_batch(
        event,
        lambda body: log.info("pdf", extra={"result": process(body), "report_id": body.get("report_id")}),
    )
