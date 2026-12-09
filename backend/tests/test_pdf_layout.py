"""Report PDF layout (FR-RPT-06): letterhead, signature and stamp."""

from app.services.pdf import SIGNATURE_FONT, ReportDoc, signature_name, to_html


def doc(**kw):
    base = dict(
        facility_name="Tiragn Teleradiology",
        facility_address="Addis Ababa, Ethiopia",
        case_number="TRG-000001",
        patient_name="Tour patient 0001",
        patient_sex="U",
        patient_dob="Unknown",
        modality="CT",
        body_part="Chest",
        priority="Emergency",
        sections=[("Findings", "One nodule.")],
        critical=False,
        radiologist_name="Dr. Rachel Morgan",
        radiologist_credentials="Verified radiologist, United States",
        signed_at_local="08 Dec 2026 02:39 EAT",
        content_sha256="ab" * 32,
        addenda=[],
    )
    return ReportDoc(**{**base, **kw})


def test_signature_name_drops_the_title():
    assert signature_name("Dr. Rachel Morgan") == "Rachel Morgan"
    assert signature_name("Dr Dawit Bekele") == "Dawit Bekele"
    assert signature_name("Hiwot Tadesse") == "Hiwot Tadesse"


def test_signed_report_has_signature_and_stamp():
    assert SIGNATURE_FONT.is_file()
    html = to_html(doc())
    assert "class='sig-script'>Rachel Morgan<" in html
    assert "class='stamp'" in html
    assert SIGNATURE_FONT.as_uri() in html


def test_unsigned_report_has_no_signature():
    html = to_html(doc(signed_at_local=""))
    assert "sig-script'>" not in html and "class='stamp'" not in html


def test_stamp_shows_the_full_date_and_no_bullets():
    from app.services.pdf import stamp_svg

    svg = stamp_svg("08 Dec 2026")
    assert ">08 Dec 2026<" in svg
    assert not any(ch in svg for ch in "•★·")
