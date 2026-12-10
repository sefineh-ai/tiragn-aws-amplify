"""Report PDF (FR-RPT-06): Tiragn letterhead with logo, patient and examination panel, sections,
radiologist name, credentials, signature block with the radiologist's signature and the Tiragn stamp, and page footer. Rendered from HTML with WeasyPrint in the PDF Lambda container image; when
WeasyPrint is not installed (local development, tests) a plain-text PDF is written instead so
the rest of the flow still works.
"""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass, field
from html import escape
from pathlib import Path


@dataclass
class ReportDoc:
    facility_name: str
    facility_address: str
    case_number: str
    patient_name: str
    patient_sex: str
    patient_dob: str
    modality: str
    body_part: str
    priority: str
    sections: list[tuple[str, str]]
    critical: bool
    radiologist_name: str
    radiologist_credentials: str
    signed_at_local: str
    content_sha256: str
    addenda: list[tuple[str, str, str]]  # (signed_at_local, radiologist, text)
    title: str = "Radiology report"
    radiologist_verified: bool = False  # blue verified badge next to the name (FR-VER-05)
    report_code: str = ""  # certificate ID, e.g. RPT-9F6B-61C3-948D
    verify_url: str = ""  # opened by the QR code
    # FR-WEB-11: section title -> its Amharic translation, for a reader who uses Tiragn in Amharic.
    # Printed beside the signed English, Amharic on the left, as on the page.
    amharic: dict[str, str] = field(default_factory=dict)


_ASSETS = Path(__file__).resolve().parent.parent / "assets"
BRAND = "#025672"
STAMP_INK = "#1f4f9e"


SIGNATURE_FONT = _ASSETS / "GreatVibes-Regular.ttf"  # SIL Open Font License, see GreatVibes-OFL.txt
SIGNATURE_INK = "#1b2f6e"


def signature_name(name: str) -> str:
    """The name as it is signed: without a leading title such as "Dr."."""
    parts = name.split()
    if parts and parts[0].rstrip(".").lower() in {"dr", "prof", "mr", "mrs", "ms"}:
        parts = parts[1:]
    return " ".join(parts) or name


# Verified badge: a scalloped blue rosette with a white check, shown next to the radiologist's name.
def verified_badge_svg() -> str:
    pts = []
    for n in range(24):
        r = 11.5 if n % 2 == 0 else 9.6
        a = math.radians(n * 15 - 90)
        pts.append(f"{12 + r * math.cos(a):.2f},{12 + r * math.sin(a):.2f}")
    return (
        "<svg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24'>"
        f"<polygon points='{' '.join(pts)}' fill='#1d9bf0' stroke='#1d9bf0' stroke-width='1.6' stroke-linejoin='round'/>"
        "<path d='M7.4 12.3l3 3 6.2-6.4' fill='none' stroke='#fff' stroke-width='2.3' stroke-linecap='round' "
        "stroke-linejoin='round'/></svg>"
    )


def qr_data_uri(url: str) -> str:
    """QR code of the verification link, as an SVG data URI (segno: pure Python)."""
    try:
        import segno
    except ImportError:
        return ""
    return segno.make(url, error="m").svg_data_uri(scale=4, border=0, dark="#111827")


def _logo_data_uri() -> str:
    try:
        raw = (_ASSETS / "tiragn-logo.svg").read_bytes()
    except OSError:
        return ""
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()


# Advance widths of DejaVu Sans Bold capitals (per 1000 em), so ring letters are spaced by
# their real width instead of one fixed angle per letter.
_W = dict(
    zip(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        map(
            int,
            "774 762 734 830 683 683 821 837 372 372 775 637 995 837 850 733 850 770 720 682 812 774 1103 771 724 725".split(),
        ),
        strict=True,
    )
)  # noqa: E501
_W.update({" ": 348, ",": 380})


def _ring(text: str, r: float, size: float, track: float, top: bool, cx: float) -> str:
    widths = [(_W.get(ch, 696) * size / 1000 + track) for ch in text]
    total = sum(widths) / r  # radians
    out, pos = [], 0.0
    for ch, w in zip(text, widths, strict=True):
        mid = (pos + w / 2) / r
        pos += w
        if ch == " ":
            continue
        angle = (-math.pi / 2 - total / 2 + mid) if top else (math.pi / 2 + total / 2 - mid)
        x, y = cx + r * math.cos(angle), cx + r * math.sin(angle)
        rot = math.degrees(angle) + (90 if top else -90)
        out.append(
            f"<text x='{x:.2f}' y='{y:.2f}' transform='rotate({rot:.2f} {x:.2f} {y:.2f})' "
            f"text-anchor='middle' dominant-baseline='central'>{escape(ch)}</text>"
        )
    return "".join(out)


def stamp_svg(signed_on: str) -> str:
    """Tiragn's round seal: double border, the company name across the top, the city across
    the bottom, and "Electronically signed" with the date in the middle. The ring letters are
    placed one by one (WeasyPrint has no reliable textPath)."""
    size, cx = 150, 75.0
    ink = STAMP_INK
    return f"""<svg xmlns='http://www.w3.org/2000/svg' width='{size}' height='{size}' viewBox='0 0 {size} {size}'>
<g fill='none' stroke='{ink}'>
<circle cx='{cx}' cy='{cx}' r='72' stroke-width='2.4'/><circle cx='{cx}' cy='{cx}' r='68.5' stroke-width='0.7'/>
<circle cx='{cx}' cy='{cx}' r='47' stroke-width='0.9'/></g>
<g fill='{ink}' font-family='DejaVu Sans' font-weight='bold' font-size='9'>{_ring("TIRAGN TELERADIOLOGY", 58, 9, 0.9, True, cx)}</g>
<g fill='{ink}' font-family='DejaVu Sans' font-weight='bold' font-size='7.4'>{_ring("ADDIS ABABA, ETHIOPIA", 58, 7.4, 0.8, False, cx)}</g>
<g fill='{ink}' font-family='DejaVu Sans' text-anchor='middle' font-weight='bold'>
<text x='{cx}' y='63' font-size='6.2' letter-spacing='0.6'>ELECTRONICALLY</text>
<text x='{cx}' y='78' font-size='13' letter-spacing='0.8'>SIGNED</text>
<line x1='50' y1='84' x2='100' y2='84' stroke='{ink}' stroke-width='0.8'/>
<text x='{cx}' y='95' font-size='8.4'>{escape(signed_on)}</text>
</g></svg>"""


def to_html(d: ReportDoc) -> str:
    def para(text: str) -> str:
        return escape(text).replace(chr(10), "<br>")

    def body(title: str, text: str) -> str:
        am = d.amharic.get(title)
        if not am:
            return f"<p>{para(text)}</p>"
        return (
            "<table class='bi'><tr>"
            f"<td lang='am'><div class='bi-label'>አማርኛ · በAmazon Translate የተተረጎመ</div><p>{para(am)}</p></td>"
            f"<td lang='en'><div class='bi-label'>English · signed original</div><p>{para(text)}</p></td>"
            "</tr></table>"
        )

    rows = "".join(f"<section><h3>{escape(t)}</h3>{body(t, b)}</section>" for t, b in d.sections if b.strip())
    adds = "".join(
        f"<div class='add'><div class='add-head'>Addendum · {escape(at)} · {escape(by)}</div>"
        f"<p>{para(tx)}</p></div>"
        for at, by, tx in d.addenda
    )
    critical = (
        "<div class='crit'><b>CRITICAL FINDING</b> · The referring clinician has been alerted.</div>"
        if d.critical
        else ""
    )
    logo = _logo_data_uri()
    logo_html = f"<img class='logo' src='{logo}' alt='Tiragn'>" if logo else "<b class='logo-text'>Tiragn</b>"
    signed_on = " ".join(d.signed_at_local.split(" ")[:3]) if d.signed_at_local else ""
    stamp = stamp_svg(signed_on) if d.signed_at_local else ""
    stamp_uri = "data:image/svg+xml;base64," + base64.b64encode(stamp.encode()).decode() if stamp else ""
    case = escape(d.case_number)
    badge = (
        "<img class='vbadge' alt='Verified radiologist' src='data:image/svg+xml;base64,"
        + base64.b64encode(verified_badge_svg().encode()).decode()
        + "'>"
        if d.radiologist_verified
        else ""
    )
    qr = qr_data_uri(d.verify_url) if d.verify_url else ""
    verify_block = (
        "<div class='cert'>"
        + (f"<img class='qr' src='{qr}' alt='QR code to verify this report'>" if qr else "")
        + "<div class='cert-text'><div class='sign-label'>Verify this report</div>"
        + (f"<div class='cert-id'>{escape(d.report_code)}</div>" if d.report_code else "")
        + (
            f"<div class='cert-url'>Scan the code or open {escape(d.verify_url)}</div>"
            if d.verify_url
            else ""
        )
        + "<div class='cert-note'>Signed electronically on Tiragn by the radiologist named above, after confirming"
        + " their password. Any change to the report after signing breaks its fingerprint.</div>"
        + f"<div class='cert-hash'>SHA-256 {escape(d.content_sha256)}</div></div></div>"
    )
    return f"""<!doctype html><html><head><meta charset='utf-8'><title>{escape(d.title)} {case}</title><style>
@font-face {{ font-family: 'Tiragn Signature'; src: url('{SIGNATURE_FONT.as_uri()}'); }}
@page {{
  size: A4; margin: 16mm 16mm 22mm;
  @bottom-left {{ content: "Tiragn teleradiology · Case {case}"; font: 7.5pt 'DejaVu Sans', 'Noto Sans Ethiopic'; color: #6b7280; }}
  @bottom-right {{ content: "Page " counter(page) " of " counter(pages); font: 7.5pt 'DejaVu Sans', 'Noto Sans Ethiopic'; color: #6b7280; }}
}}
* {{ box-sizing: border-box; }}
body {{ font-family: 'DejaVu Sans', 'Noto Sans Ethiopic', sans-serif; font-size: 10pt; line-height: 1.5; color: #1f2933; margin: 0; }}
.top {{ display: flex; justify-content: space-between; align-items: flex-end; padding-bottom: 10px; border-bottom: 2.5px solid {BRAND}; }}
.logo {{ height: 15mm; }}
.logo-text {{ font-size: 20pt; color: {BRAND}; }}
.top-right {{ text-align: right; }}
.doc-title {{ font-size: 15pt; font-weight: bold; color: {BRAND}; letter-spacing: 0.02em; margin: 0; }}
.facility {{ font-size: 8.5pt; color: #4b5563; margin-top: 2px; }}
.accent {{ height: 3px; background: linear-gradient(90deg, {BRAND} 0 70%, #f47230 70% 100%); margin: 2px 0 14px; }}
.meta {{ width: 100%; border-collapse: separate; border-spacing: 0; background: #f3f7f9; border: 1px solid #d8e3e8; border-radius: 6px; margin-bottom: 14px; }}
.meta td {{ padding: 6px 10px; vertical-align: top; width: 25%; }}
.meta .k {{ font-size: 7.2pt; text-transform: uppercase; letter-spacing: 0.08em; color: #6b7280; display: block; }}
.meta .v {{ font-weight: bold; color: #111827; }}
.meta tr + tr td {{ border-top: 1px solid #e2eaee; }}
.crit {{ background: #b42318; color: #fff; padding: 7px 12px; border-radius: 5px; margin: 0 0 14px; font-size: 9.5pt; }}
section {{ margin: 0 0 10px; break-inside: avoid; }}
h3 {{ font-size: 8.6pt; text-transform: uppercase; letter-spacing: 0.1em; color: {BRAND}; margin: 0 0 3px; padding-bottom: 2px; border-bottom: 1px solid #e5e7eb; }}
section p {{ margin: 0; }}
.bi {{ width: 100%; border-collapse: separate; border-spacing: 6px 0; margin: 0 -6px; table-layout: fixed; }}
.bi td {{ width: 50%; vertical-align: top; padding: 4px 7px; border: 1px solid #e2eaee; border-radius: 4px; }}
.bi td[lang='am'] {{ background: #f8fafb; }}
.bi-label {{ font-size: 6.8pt; font-weight: bold; color: #6b7280; margin-bottom: 1px; }}
.add {{ margin: 12px 0; padding: 8px 12px; border-left: 3px solid #f47230; background: #fff7f2; break-inside: avoid; }}
.add-head {{ font-size: 8.5pt; font-weight: bold; color: #9a3412; }}
.add p {{ margin: 3px 0 0; }}
.sign {{ display: flex; justify-content: space-between; align-items: center; margin-top: 22px; padding-top: 12px; border-top: 1px solid #d1d5db; break-inside: avoid; }}
.sign-name {{ font-size: 11.5pt; font-weight: bold; color: #111827; }}
.vbadge {{ width: 13px; height: 13px; margin-left: 5px; vertical-align: -1px; }}
.sign-line {{ color: #4b5563; font-size: 9pt; }}
.sign-label {{ font-size: 7.2pt; text-transform: uppercase; letter-spacing: 0.08em; color: #6b7280; margin-bottom: 3px; }}
.sign-who {{ flex: 1.1; }}
.sign-hand {{ flex: 1; text-align: center; padding: 0 10px; }}
.sig-script {{ font-family: 'Tiragn Signature', cursive; font-size: 25pt; line-height: 1.1; color: {SIGNATURE_INK}; white-space: nowrap; transform: rotate(-3deg); margin-bottom: -4px; }}
.sig-rule {{ border-top: 1px solid #9ca3af; margin: 0 6px 3px; }}
.stamp {{ width: 33mm; height: 33mm; transform: rotate(-6deg); opacity: 0.92; }}
.cert {{ display: flex; gap: 12px; align-items: center; margin-top: 16px; padding: 10px 12px; border: 1px solid #d8e3e8; border-radius: 6px; background: #f8fafb; break-inside: avoid; }}
.qr {{ width: 24mm; height: 24mm; flex: none; }}
.cert-text {{ flex: 1; min-width: 0; }}
.cert-id {{ font-size: 12pt; font-weight: bold; color: {BRAND}; letter-spacing: 0.06em; }}
.cert-url {{ font-size: 8pt; color: #374151; margin: 1px 0 3px; word-break: break-all; }}
.cert-note {{ font-size: 7pt; color: #6b7280; }}
.cert-hash {{ font-size: 6.6pt; color: #6b7280; word-break: break-all; margin-top: 2px; }}
</style></head><body>
<div class='top'>{logo_html}<div class='top-right'><p class='doc-title'>{escape(d.title).upper()}</p>
<div class='facility'>{escape(d.facility_name)}{" · " + escape(d.facility_address) if d.facility_address else ""}</div></div></div>
<div class='accent'></div>
<table class='meta'>
<tr><td><span class='k'>Patient</span><span class='v'>{escape(d.patient_name)}</span></td>
<td><span class='k'>Sex</span><span class='v'>{escape(d.patient_sex)}</span></td>
<td><span class='k'>Date of birth</span><span class='v'>{escape(d.patient_dob)}</span></td>
<td><span class='k'>Report ID</span><span class='v'>{escape(d.report_code) or case}</span></td></tr>
<tr><td><span class='k'>Examination</span><span class='v'>{escape(d.modality)} {escape(d.body_part)}</span></td>
<td><span class='k'>Case</span><span class='v'>{case}</span></td>
<td><span class='k'>Priority</span><span class='v'>{escape(d.priority)}</span></td>
<td><span class='k'>Signed</span><span class='v'>{escape(d.signed_at_local)}</span></td></tr>
</table>
{critical}{rows}{adds}
<div class='sign'><div class='sign-who'><div class='sign-label'>Reported and electronically signed by</div>
<div class='sign-name'>{escape(d.radiologist_name)}{badge}</div>
<div class='sign-line'>{escape(d.radiologist_credentials)}</div>
<div class='sign-line'>Signed {escape(d.signed_at_local)}</div></div>
{f"<div class='sign-hand'><div class='sig-script'>{escape(signature_name(d.radiologist_name))}</div><div class='sig-rule'></div><div class='sign-label'>Signature</div></div>" if d.signed_at_local else ""}
{f"<img class='stamp' src='{stamp_uri}' alt='Tiragn stamp'>" if stamp_uri else ""}</div>
{verify_block}
</body></html>"""


def render(d: ReportDoc) -> bytes:
    html = to_html(d)
    try:
        from weasyprint import HTML  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001 - WeasyPrint missing or its native libraries absent
        return _plain_pdf(d)
    return HTML(string=html).write_pdf()


def _plain_pdf(d: ReportDoc) -> bytes:
    """Minimal single-font PDF; used only where WeasyPrint is unavailable."""
    lines = [
        d.facility_name,
        d.facility_address,
        "",
        d.title + ("  [CRITICAL FINDING]" if d.critical else ""),
        f"Case {d.case_number}  Priority {d.priority}",
        f"Patient {d.patient_name}  {d.patient_sex}  {d.patient_dob}",
        f"Examination {d.modality} {d.body_part}",
        "",
    ]
    for title, body in d.sections:
        if body.strip():
            lines += [title.upper(), *body.splitlines(), ""]
    for at, by, tx in d.addenda:
        lines += [f"ADDENDUM {at} {by}", *tx.splitlines(), ""]
    lines += [
        f"Electronically signed by {d.radiologist_name}",
        d.radiologist_credentials,
        f"Signed {d.signed_at_local}",
        f"SHA-256 {d.content_sha256}",
    ]
    wrapped: list[str] = []
    for line in lines:
        while len(line) > 95:
            wrapped.append(line[:95])
            line = line[95:]
        wrapped.append(line)

    def esc(s: str) -> str:
        return (
            s.encode("latin-1", "replace")
            .decode("latin-1")
            .replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
        )

    pages = [wrapped[i : i + 60] for i in range(0, len(wrapped), 60)] or [[""]]
    objs: list[bytes] = []
    kids = []
    font_id = 3 + 2 * len(pages)
    for i, page in enumerate(pages):
        page_id, content_id = 3 + 2 * i, 4 + 2 * i
        kids.append(f"{page_id} 0 R")
        text = "BT /F1 9 Tf 50 800 Td 12 TL " + " ".join(f"({esc(line)}) '" for line in page) + " ET"
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode()
        )
        stream = text.encode("latin-1")
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    head = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode(),
    ]
    allobjs = head + objs + [b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, obj in enumerate(allobjs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(allobjs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer << /Size {len(allobjs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
