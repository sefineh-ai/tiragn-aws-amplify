"""Public judge tour: realistic sample cases, readable without sign-in, isolated from the clinical workflow."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import queued_case
from sqlalchemy import text
from test_uploads_ingest import make_dicom, proxy, stow  # noqa: F401  fixtures

from app import db as dbm
from app.models import Report
from app.services import reports, tour
from app.services.tour_data import CASES

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)


@pytest.fixture
def seeded(engine, stow, monkeypatch):  # noqa: F811
    from app.services import queue

    sent = []
    monkeypatch.setattr(queue, "send", lambda url, msg: sent.append(msg))

    def account(email, name):
        sub = f"tour-{email.split('@')[0]}"
        with engine.begin() as c:
            c.execute(text('insert into auth."user"(id, email) values (:s, :e)'), {"s": sub, "e": email})
        return sub

    def fetch(series_uid):
        study = f"1.2.840.99.{abs(hash(series_uid)) % 10**8}"
        return [make_dicom(study, name="Lidc^Source") for _ in range(2)]

    results = []
    for _ in range(len(CASES) + 1):
        with dbm.session_scope() as s:
            results.append(tour.seed(s, fetch=fetch, make_account=account, now=NOW))
    assert [r["remaining"] for r in results[:-1]] == list(range(len(CASES) - 1, -1, -1))
    assert results[-1] == {"created": None, "remaining": 0}  # running it again changes nothing
    return {"stored": stow, "sent": sent}


def test_seed_builds_twelve_realistic_cases(client, seeded, engine):
    with engine.begin() as c:
        rows = (
            c.execute(text("select tour_key, status, priority, submitted_at, reported_at from cases"))
            .mappings()
            .all()
        )
        users = c.execute(text("select role, status from users where email like 'tour-%'")).all()
        unread = c.execute(text("select count(*) from notifications where read_at is null")).scalar_one()
        windows = c.execute(text("select count(*) from availability_windows")).scalar_one()
    by = {r["tour_key"]: r for r in rows}
    assert len(rows) == 12 and sum(r["status"] == "reported" for r in rows) == 11
    assert by["waiting-urgent-ct"]["status"] == "queued"
    story = by["night-emergency-ct"]
    assert story["submitted_at"] == datetime(2026, 12, 7, 23, 0, tzinfo=UTC)  # 02:00 in Addis Ababa
    assert (story["reported_at"] - story["submitted_at"]) == timedelta(minutes=39)
    assert unread == 1  # only the story case's report is unopened by the referring physician
    assert sorted(users) == [("physician", "suspended")] + [("radiologist", "suspended")] * 4
    assert windows == 28  # four radiologists, every day of the week
    assert b"Lidc^Source" not in b"".join(seeded["stored"])  # de-identified like any upload
    with dbm.session_scope() as s:
        assert all(reports.verify(r) for r in s.query(Report).all())


def test_public_tour_api_needs_no_sign_in(client, seeded):
    out = client.get("/api/v1/tour")
    assert out.status_code == 200
    body = out.json()
    story = body["story"]
    assert story["turnaround_minutes"] == 39.0 and story["target_minutes"] == 60 and story["night"]
    assert story["radiologist"]["country"] == "US" and story["report"]["hash_verified"]
    assert story["physician_read_at"] is None
    assert body["waiting"]["status"] == "queued" and body["waiting"]["radiologist"] is None
    assert len(body["completed"]) == 10 and all(c["physician_read_at"] for c in body["completed"])
    assert {c["radiologist"]["country"] for c in body["completed"]} == {"ET", "US"}
    assert len(body["inbox"]) == 11 and sum(n["read_at"] is None for n in body["inbox"]) == 1
    assert body["platform"]["turnaround"]["overall"]["count"] == 11
    assert all(not h["uncovered"] for h in body["platform"]["coverage"]["hours"])  # 24-hour coverage
    assert "Tour patient" not in out.text and "patient_name" not in out.text
    assert "cases_per_radiologist" not in body["platform"]


def test_tour_cases_stay_out_of_the_clinical_workflow(client, seeded, make_user, engine):
    rad = make_user("radiologist")
    patient = make_user("patient")
    real = queued_case(client, patient)
    with engine.begin() as c:
        waiting = c.execute(text("select id from cases where tour_key = 'waiting-urgent-ct'")).scalar_one()
    queue_ids = [c["id"] for c in client.get("/api/v1/queue", headers=rad.headers).json()["cases"]]
    assert real["id"] in queue_ids and str(waiting) not in queue_ids
    assert client.post(f"/api/v1/cases/{waiting}/claim", headers=rad.headers).status_code in (403, 404, 409)
    admin = make_user("admin")
    dash = client.get("/api/v1/admin/metrics", headers=admin.headers).json()
    # The admin dashboard counts the tour's sample cases and radiologists with real ones.
    assert dash["turnaround"]["overall"]["count"] > 0
    assert dash["status_counts"].get("reported", 0) > 0
    assert any(h["by_country"]["US"] > 0 for h in dash["coverage"]["hours"])


def test_waiting_case_stays_about_twenty_minutes_old(seeded, engine):
    later = NOW + timedelta(days=20)
    with dbm.session_scope() as s:
        assert tour.keep_waiting_fresh(s, later)
    with dbm.session_scope() as s:
        assert not tour.keep_waiting_fresh(s, later)  # already fresh
    with engine.begin() as c:
        sub, hist = c.execute(
            text(
                "select c.submitted_at, min(h.created_at) from cases c join case_status_history h on h.case_id = c.id "
                "where c.tour_key = 'waiting-urgent-ct' group by c.submitted_at"
            )
        ).one()
    assert sub == later - timedelta(minutes=23) and hist == sub


def test_proxy_serves_tour_studies_to_everyone_and_nothing_else(client, seeded, proxy, make_user, engine):  # noqa: F811
    with engine.begin() as c:
        uid = c.execute(
            text(
                "select s.study_instance_uid from case_studies s join cases c on c.id = s.case_id "
                "where c.tour_key = 'night-emergency-ct'"
            )
        ).scalar_one()
    assert proxy.get(f"/dicomweb/studies/{uid}/series").status_code == 200
    assert proxy.get(f"/dicomweb/studies?StudyInstanceUID={uid}").status_code == 200
    patient = make_user("patient")
    case = queued_case(client, patient)
    with engine.begin() as c:
        c.execute(
            text(
                "insert into case_studies(case_id, study_instance_uid, ingest_status) values (:c, '1.2.3.9', 'imported')"
            ),
            {"c": case["id"]},
        )
    assert proxy.get("/dicomweb/studies/1.2.3.9/series").status_code == 401
    assert (
        proxy.get("/dicomweb/studies/1.2.3.9/series", headers={"authorization": "Bearer junk"}).status_code
        == 401
    )
    assert (
        proxy.get(f"/dicomweb/studies/{uid}/series", headers={"authorization": "Bearer junk"}).status_code
        == 401
    )
    # Anyone signed in (any role, no relation to the tour case) sees the tour images too, as a
    # visitor does; their token still does not open anybody else's study.
    outsider = make_user("physician")
    assert proxy.get(f"/dicomweb/studies/{uid}/series", headers=outsider.headers).status_code == 200
    assert proxy.get("/dicomweb/studies/1.2.3.9/series", headers=outsider.headers).status_code == 403


def test_tour_report_pdf_is_made_but_nobody_is_notified(seeded, engine):
    from jobs import pdf

    with engine.begin() as c:
        before = c.execute(text("select count(*) from notifications")).scalar_one()
    assert pdf.process(seeded["sent"][0]) == "report"
    with engine.begin() as c:
        assert c.execute(text("select count(*) from reports where pdf_s3_key is not null")).scalar_one() == 1
        assert c.execute(text("select count(*) from notifications")).scalar_one() == before


def test_tour_pdfs_can_be_redrawn_but_real_reports_cannot(seeded, engine, monkeypatch):
    from app.db import session_scope
    from app.services import operator, storage
    from jobs import pdf

    puts = []
    monkeypatch.setattr(storage, "put_bytes", lambda key, data, ctype: puts.append(key))
    first = seeded["sent"][0]
    assert pdf.process(first) == "report"
    assert len(puts) == 1
    assert pdf.process(first) == "report"  # an existing PDF is not drawn again
    assert len(puts) == 1

    seeded["sent"].clear()
    with session_scope() as db:
        queued = operator.run(db, {"ops": "tour_pdfs"})["queued"]
    assert queued == len(seeded["sent"]) > 0
    assert all(m["redraw"] is True and m["kind"] == "report" for m in seeded["sent"])
    for m in seeded["sent"]:
        pdf.process(m)
    assert len(puts) == 1 + queued  # every tour report is redrawn, including the one that had a PDF

    with engine.begin() as c:  # the same flag on a real case changes nothing
        c.execute(text("update cases set tour_key = null"))
    pdf.process({**first, "redraw": True})
    assert len(puts) == 1 + queued


def test_license_check_leaves_tour_radiologists_approved_and_redraw_restores_them(seeded, engine):
    from app.db import session_scope
    from app.services import operator
    from jobs import timers

    approved = "select count(*) from radiologist_profiles where verification_status = 'approved'"
    with engine.begin() as c:
        before = c.execute(text(approved)).scalar_one()
    assert before > 0
    timers.license_check()
    with engine.begin() as c:
        assert c.execute(text(approved)).scalar_one() == before
        c.execute(
            text("update radiologist_profiles set verification_status = 'expired'")
        )  # as an older check did
    with session_scope() as db:
        assert operator.run(db, {"ops": "tour_pdfs"})["reapproved"] == before
    with engine.begin() as c:
        assert c.execute(text(approved)).scalar_one() == before


def test_story_referral_is_in_amharic_with_english_beside_it(client, seeded, engine, monkeypatch):
    """FR-WEB-11 on the public tour: the 2 a.m. referral is written in Amharic and our radiologists
    read it in English; the referring physician reads the signed report in Amharic. The public page
    never calls Amazon Translate; the operator command does."""
    from app.config import get_settings
    from app.services import translation

    calls = []

    def fake(text, source, target):
        calls.append((source, target))
        return f"[{target}] {text}"

    body = client.get("/api/v1/tour").json()
    assert translation.is_amharic(body["story"]["clinical_history"])
    assert body["story"]["translations"] == {}  # tests translate nothing at seeding
    assert body["story"]["report"]["translations"] == {}
    monkeypatch.setattr(get_settings(), "translate_backend", "aws")
    monkeypatch.setattr(translation, "_translate", fake)
    monkeypatch.setattr(translation, "_client", lambda: None)
    client.get("/api/v1/tour")
    assert calls == []  # the public page only reads stored translations
    with dbm.session_scope() as s:
        assert tour.refresh_text(s) == {"updated": 0, "translated": 6}
    # The Amharic history and question into English; the four report sections into Amharic.
    # The other tour cases are shown in English only.
    assert sorted(calls) == [("am", "en")] * 2 + [("en", "am")] * 4
    tour_body = client.get("/api/v1/tour").json()
    assert all(not c["translations"] for c in tour_body["completed"])
    story = tour_body["story"]
    assert set(story["report"]["translations"]) == {"technique", "comparison", "findings", "impression"}
    assert story["report"]["translations"]["impression"] == {
        "lang": "am",
        "text": f"[am] {story['report']['sections']['impression']}",
    }
    assert story["translations"]["clinical_history"]["lang"] == "en"
    assert story["translations"]["clinical_question"]["text"].startswith("[en] ")
    assert story["report"]["hash_verified"]  # the report and its signature are untouched
    with engine.begin() as c:  # an environment seeded with the old English text is brought up to date
        c.execute(
            text("update cases set clinical_history = 'Old text.' where tour_key = 'night-emergency-ct'")
        )
        c.execute(text("delete from translations where field = 'clinical_history'"))
        c.execute(text("update users set language = 'en' where email = 'tour-physician@tiragn.com.et'"))
    with dbm.session_scope() as s:
        assert tour.refresh_text(s)["updated"] == 2  # the history, and the physician reads Amharic
    assert len(calls) == 7  # the history again; the rest was already translated
