"""Reporting (FR-RPT) and report integrity (FR-SEC-12).

A signed report is locked (the database refuses content changes), stored with signer, time and
the SHA-256 of a canonical JSON form of its content. Any mismatch when it is read back raises
an alert in the logs (`report.hash_mismatch`), which a CloudWatch metric filter turns into an
alarm.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime

from app.models import Addendum, Report

log = logging.getLogger("tiragn.reports")

SECTION_KEYS = [
    "clinical_information",
    "technique",
    "comparison",
    "findings",
    "impression",
    "recommendations",
]
MAX_SECTION_CHARS = 20_000


def canonical(report: Report, signed_at: datetime) -> bytes:
    body = {
        "report_id": str(report.id),
        "case_id": str(report.case_id),
        "radiologist_id": str(report.radiologist_id),
        "sections": {k: report.sections.get(k, "") for k in sorted(report.sections)},
        "critical_finding": bool(report.critical_finding),
        "signed_at": signed_at.isoformat(),
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def report_hash(report: Report, signed_at: datetime) -> str:
    return hashlib.sha256(canonical(report, signed_at)).hexdigest()


def addendum_hash(add: Addendum, signed_at: datetime) -> str:
    body = {
        "addendum_id": str(add.id),
        "report_id": str(add.report_id),
        "radiologist_id": str(add.radiologist_id),
        "text": add.text,
        "signed_at": signed_at.isoformat(),
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def verify(report: Report) -> bool:
    """FR-SEC-12: recompute the hash of a signed report."""
    if report.status != "signed" or report.signed_at is None or not report.content_sha256:
        return True
    ok = report_hash(report, report.signed_at) == report.content_sha256
    if not ok:
        log.error(
            "report.hash_mismatch",
            extra={
                "report_id": str(report.id),
                "case_id": str(report.case_id),
                "alert": "report_hash_mismatch",
            },
        )
    return ok


def verify_addendum(add: Addendum) -> bool:
    ok = addendum_hash(add, add.signed_at) == add.content_sha256
    if not ok:
        log.error(
            "report.hash_mismatch",
            extra={
                "report_id": str(add.report_id),
                "addendum_id": str(add.id),
                "alert": "report_hash_mismatch",
            },
        )
    return ok


def clean_sections(sections: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in sections.items():
        if key not in SECTION_KEYS:
            continue
        out[key] = str(value)[:MAX_SECTION_CHARS]
    return out


def initial_sections(template_sections: list[dict], clinical_history: str) -> dict[str, str]:
    out = {s["key"]: s.get("default", "") for s in template_sections if s.get("key") in SECTION_KEYS}
    if not out.get("clinical_information"):
        out["clinical_information"] = clinical_history
    return out


def report_code(report_id: uuid.UUID) -> str:
    """The report's public certificate ID, printed on the PDF and used by the QR code: the first
    12 hex digits of its UUID, e.g. RPT-9F6B-61C3-948D (no patient information in it)."""
    h = report_id.hex[:12].upper()
    return f"RPT-{h[:4]}-{h[4:8]}-{h[8:12]}"


def parse_report_code(code: str) -> str | None:
    """RPT-9F6B-61C3-948D -> the UUID text prefix '9f6b61c3-948d', or None if malformed."""
    h = code.strip().upper().removeprefix("RPT").replace("-", "")
    if len(h) != 12 or any(c not in "0123456789ABCDEF" for c in h):
        return None
    h = h.lower()
    return f"{h[:8]}-{h[8:12]}"


def verify_url(report_id: uuid.UUID) -> str:
    from app.config import get_settings

    return f"{get_settings().frontend_url.rstrip('/')}/verify/{report_code(report_id)}"


def pdf_key(report: Report) -> str:
    return f"reports/{report.case_id}/{report.id}.pdf"


def addendum_pdf_key(report: Report, addendum_id: uuid.UUID) -> str:
    return f"reports/{report.case_id}/addenda/{addendum_id}.pdf"
