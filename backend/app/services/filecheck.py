"""File type checks by content, not by name (FR-SEC-09, FR-DCM-01, FR-DCM-04).

DICOM: 128-byte preamble then "DICM". ZIP archives of DICOM are accepted for the DICOM kind
and unpacked by the ingestion worker. Executables and unknown types are rejected.
"""

from __future__ import annotations

HEAD_BYTES = 132

_EXECUTABLE = (b"MZ", b"\x7fELF", b"\xfe\xed\xfa", b"\xcf\xfa\xed\xfe", b"#!")


def sniff(head: bytes) -> str | None:
    if len(head) >= 132 and head[128:132] == b"DICM":
        return "application/dicom"
    if head.startswith(b"PK\x03\x04"):
        return "application/zip"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    return None


ALLOWED = {
    "dicom_upload": {"application/dicom", "application/zip"},
    "image": {"image/jpeg", "image/png"},
    "document": {"application/pdf"},
    "message_attachment": {"application/pdf", "image/jpeg", "image/png"},
}


def check(kind: str, head: bytes) -> tuple[str | None, str | None]:
    """Return (detected_mime, rejection_reason)."""
    if any(head.startswith(sig) for sig in _EXECUTABLE):
        return None, "Executable files are not allowed"
    mime = sniff(head)
    if mime is None:
        return None, "Unknown file type"
    if mime not in ALLOWED.get(kind, set()):
        return mime, f"{mime} is not accepted as {kind.replace('_', ' ')}"
    return mime, None
