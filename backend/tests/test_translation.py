"""FR-WEB-11: Amharic <-> English beside the original, for our radiologists in Ethiopia and in the US."""

from __future__ import annotations

import pytest
from conftest import queued_case
from sqlalchemy import text

from app.auth import ReauthResult
from app.config import get_settings
from app.services import translation

HISTORY_AM = "ከትናንት ምሽት ጀምሮ ሁለት ጊዜ ደም አስሏል። የትንፋሽ ማጠር አለበት።"
QUESTION_AM = "በሳንባ ውስጥ ከባድ ችግር አለ?"


def _fake_translate(monkeypatch, calls: list | None = None):
    """Amazon Translate stand-in: tags the text with the language it was translated into."""
    monkeypatch.setattr(get_settings(), "translate_backend", "aws")

    def fake(text: str, source: str, target: str) -> str:
        if calls is not None:
            calls.append((source, target))
        return f"[{target}] {text}"

    monkeypatch.setattr(translation, "_translate", fake)


def test_detects_amharic_and_splits_long_text():
    assert translation.is_amharic(HISTORY_AM)
    assert not translation.is_amharic("Coughed up blood twice since the evening.")
    assert translation.is_amharic("CT ደረት፦ ከትናንት ጀምሮ ሳል አለበት")  # mostly Amharic with an English term
    assert translation.target_for("Cough.", amharic_readers=False) is None
    assert translation.target_for("Cough.", amharic_readers=True) == "am"
    assert translation.target_for(HISTORY_AM, amharic_readers=False) == "en"
    long = HISTORY_AM * 400  # about 48 KB of UTF-8: more than one Translate request holds
    chunks = translation._chunks(long)
    assert len(chunks) > 1 and "".join(chunks) == long
    assert all(len(c.encode()) <= translation.MAX_BYTES for c in chunks)


@pytest.mark.parametrize("country", ["ET", "US"])  # the same for our radiologists in both countries
def test_amharic_history_reaches_our_radiologists_in_english(client, make_user, monkeypatch, country):
    calls: list = []
    _fake_translate(monkeypatch, calls)
    monkeypatch.setattr(
        "app.routers.reports.reauthenticate", lambda *a, **k: ReauthResult(two_factor_enabled=False)
    )
    patient = make_user("patient")
    client.patch("/api/v1/me", headers=patient.headers, json={"language": "am"})
    case = queued_case(client, patient, clinical_history=HISTORY_AM, clinical_question=QUESTION_AM)
    assert case["translations"]["clinical_history"] == {"lang": "en", "text": f"[en] {HISTORY_AM}"}
    assert case["clinical_history"] == HISTORY_AM  # the original is never replaced

    # Translated once and stored: viewing again calls Amazon Translate no more.
    before = len(calls)
    client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers)
    assert len(calls) == before

    rad = make_user("radiologist", country=country)
    assert client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).status_code == 201
    rep = client.post(f"/api/v1/cases/{case['id']}/report", headers=rad.headers, json={}).json()
    assert (
        rep["sections"]["clinical_information"] == f"[en] {HISTORY_AM}"
    )  # the English report starts in English
    assert rep["translations"] == {}  # drafts are not translated while being typed

    # The radiologist writes in English; the patient, who uses Amharic, gets it back in Amharic.
    m = client.post(
        f"/api/v1/cases/{case['id']}/messages",
        headers=rad.headers,
        json={"body": "Is the cough getting worse?"},
    ).json()
    assert m["translations"]["body"] == {"lang": "am", "text": "[am] Is the cough getting worse?"}
    reply = client.post(
        f"/api/v1/cases/{case['id']}/messages", headers=patient.headers, json={"body": "አዎ፣ እየባሰ ነው።"}
    )
    assert reply.json()["translations"]["body"]["lang"] == "en"
    listed = client.get(f"/api/v1/cases/{case['id']}/messages", headers=rad.headers).json()
    assert [x["translations"]["body"]["lang"] for x in listed] == ["am", "en"]

    client.put(
        f"/api/v1/reports/{rep['id']}",
        headers=rad.headers,
        json={"sections": {"findings": "A 32 mm mass in the left lung.", "impression": "Suspicious mass."}},
    )
    signed = client.post(
        f"/api/v1/reports/{rep['id']}/sign", headers=rad.headers, json={"password": "x" * 12}
    )
    assert signed.status_code == 200, signed.text
    seen = client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()["report"]
    assert seen["sections"]["findings"] == "A 32 mm mass in the left lung."  # the signed English text
    assert seen["translations"]["findings"] == {"lang": "am", "text": "[am] A 32 mm mass in the left lung."}
    assert seen["integrity_ok"] is True  # the translation is not part of the fingerprint


def test_english_only_cases_are_not_translated(client, make_user, monkeypatch, engine):
    calls: list = []
    _fake_translate(monkeypatch, calls)
    physician = make_user("physician")  # uses Tiragn in English
    case = queued_case(client, physician, clinical_history="Cough for two weeks.")
    assert case["translations"] == {}
    assert calls == []
    with engine.connect() as c:
        assert c.execute(text("select count(*) from translations")).scalar() == 0


def test_a_failed_translation_shows_the_original_and_retries_later(client, make_user, monkeypatch):
    monkeypatch.setattr(get_settings(), "translate_backend", "aws")

    def down(*_a):
        raise RuntimeError("service unavailable")

    monkeypatch.setattr(translation, "_translate", down)
    patient = make_user("patient")
    case = queued_case(client, patient, clinical_history=HISTORY_AM)
    assert case["clinical_history"] == HISTORY_AM and case["translations"] == {}
    _fake_translate(monkeypatch)
    again = client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()
    assert again["translations"]["clinical_history"]["lang"] == "en"


# ----------------------------------------------------------------------------- defects found in review


def test_english_with_an_amharic_name_stays_english_and_the_reverse():
    assert not translation.is_amharic("Patient ሰላም ገብሬ has had a cough for two weeks.")
    assert translation.is_amharic("CT ደረት፦ ከትናንት ጀምሮ ሳል አለበት።")
    assert not translation.is_amharic("12.5 mm")  # no words at all


def test_long_text_is_never_split_inside_a_number_or_over_the_byte_limit():
    text = "Nodule 3.2 cm in the left lung, 4.5 cm from the hilum. " * 400  # about 22 KB
    chunks = translation._chunks(text)
    assert len(chunks) > 1 and "".join(chunks) == text
    for left, right in zip(chunks, chunks[1:], strict=False):
        assert left.endswith((". ", "\n", "።")) or right[0].isspace() or left.endswith(" ")
        assert not (left[-1].isdigit() or left.endswith(".")) or not right[0].isdigit()
    wide = "😀" * 5000  # 4-byte characters with no spaces: the old fallback cut exceeded 10,000 bytes
    parts = translation._chunks(wide)
    assert "".join(parts) == wide and all(len(p.encode()) <= translation.MAX_BYTES for p in parts)


def test_a_slow_translate_is_deferred_instead_of_holding_the_request(client, make_user, monkeypatch):
    import time

    monkeypatch.setattr(get_settings(), "translate_backend", "aws")
    monkeypatch.setattr(translation, "BUDGET_SECONDS", 0.2)
    monkeypatch.setattr(translation, "_client", lambda: None)
    monkeypatch.setattr(translation, "_translate", lambda text, s, t: time.sleep(1.5) or f"[{t}] {text}")
    patient = make_user("patient")
    started = time.monotonic()
    case = queued_case(client, patient, clinical_history=HISTORY_AM)
    assert time.monotonic() - started < 1.4  # did not wait for Amazon Translate
    assert case["translations"] == {}
    _fake_translate(monkeypatch)
    again = client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()
    assert again["translations"]["clinical_history"]["lang"] == "en"  # made on the next view


def test_claims_releases_and_signing_never_wait_on_translate(client, make_user, monkeypatch):
    calls: list = []
    _fake_translate(monkeypatch, calls)
    monkeypatch.setattr(
        "app.routers.reports.reauthenticate", lambda *a, **k: ReauthResult(two_factor_enabled=False)
    )
    patient = make_user("patient")
    client.patch("/api/v1/me", headers=patient.headers, json={"language": "am"})
    case = queued_case(client, patient, clinical_history="Cough.", clinical_question="Pneumonia?")
    rad = make_user("radiologist")
    calls.clear()
    assert client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).status_code == 201
    r = client.post(f"/api/v1/cases/{case['id']}/release", headers=rad.headers, json={"reason": "wrong case"})
    assert r.status_code == 200, r.text
    assert client.post(f"/api/v1/cases/{case['id']}/claim", headers=rad.headers).status_code == 201
    rep = client.post(f"/api/v1/cases/{case['id']}/report", headers=rad.headers, json={}).json()
    client.put(
        f"/api/v1/reports/{rep['id']}",
        headers=rad.headers,
        json={"sections": {"findings": "Clear lungs.", "impression": "Normal."}},
    )
    signed = client.post(
        f"/api/v1/reports/{rep['id']}/sign", headers=rad.headers, json={"password": "x" * 12}
    )
    assert signed.status_code == 200, signed.text
    assert calls == []  # nothing translated while the claim or the report was locked
    seen = client.get(f"/api/v1/cases/{case['id']}", headers=patient.headers).json()
    assert seen["report"]["translations"]["findings"]["lang"] == "am"  # made when the patient looks


def test_emails_are_sent_as_utf8_and_staff_get_english(make_user, monkeypatch):
    from app.db import session_scope
    from app.models import User
    from app.services import notify

    sent_mail: list[dict] = []

    class FakeSes:
        def send_email(self, **kw):
            sent_mail.append(kw)
            return {"MessageId": "m-1"}

    monkeypatch.setattr(get_settings(), "notify_backend", "aws")
    monkeypatch.setattr(notify, "_ses", lambda: FakeSes())
    patient, rad = make_user("patient"), make_user("radiologist")
    with session_scope() as db:
        for actor in (patient, rad):
            u = db.get(User, actor.id)
            assert u is not None
            u.language = "am"  # a radiologist whose browser happened to be in Amharic
        rows = notify.notify(
            db,
            db.get(User, patient.id),
            "message.created",
            "New message on case TRG-000042",
            "Dr. Abebe sent a message.",
        )
        rows += notify.notify(
            db,
            db.get(User, rad.id),
            "message.created",
            "New message on case TRG-000042",
            "Selam sent a message.",
        )
        email_ids = [r.id for r in rows if r.channel == "email"]
    with session_scope() as db:
        for i in email_ids:
            notify.deliver(db, i)
    assert len(sent_mail) == 2
    by_subject = {m["Content"]["Simple"]["Subject"]["Data"]: m["Content"]["Simple"] for m in sent_mail}
    amharic = by_subject["በጉዳይ TRG-000042 ላይ አዲስ መልዕክት"]  # the patient, in Amharic
    assert amharic["Subject"]["Charset"] == "UTF-8"
    assert amharic["Body"]["Text"]["Charset"] == "UTF-8" and amharic["Body"]["Html"]["Charset"] == "UTF-8"
    assert "ጥራኝን ይክፈቱ" in amharic["Body"]["Html"]["Data"]  # "Open Tiragn": no case in this test
    staff = by_subject["New message on case TRG-000042"]  # our radiologist, in English
    assert "Open Tiragn" in staff["Body"]["Html"]["Data"]


def test_queue_page_translates_all_cases_within_one_budget(client, make_user, monkeypatch):
    """Each case on the queue page used to get its own 10-second wait, one after another."""
    import time

    monkeypatch.setattr(get_settings(), "translate_backend", "aws")
    monkeypatch.setattr(translation, "BUDGET_SECONDS", 0.5)
    monkeypatch.setattr(translation, "_client", lambda: None)
    monkeypatch.setattr(translation, "_translate", lambda text, s, t: f"[{t}] {text}")
    patient = make_user("patient")
    ids = [queued_case(client, patient, clinical_question=f"ሳንባው ላይ ችግር አለ? ጉዳይ {n}")["id"] for n in range(4)]
    from app.db import session_scope
    from app.models import CaseStudy

    with session_scope() as db:  # forget the translations the submit pages made
        db.execute(translation.Translation.__table__.delete())
        for uid, n in (("1.2.3.1", 3), ("1.2.3.2", 4)):  # case 0 has two studies; the others none
            db.add(
                CaseStudy(
                    case_id=ids[0],
                    study_instance_uid=uid,
                    series_count=1,
                    instance_count=n,
                    ingest_status="imported",
                )
            )
    monkeypatch.setattr(translation, "_translate", lambda text, s, t: time.sleep(1) or f"[{t}] {text}")
    rad = make_user("radiologist")
    started = time.monotonic()
    rows = client.get("/api/v1/queue", headers=rad.headers).json()["cases"]
    assert time.monotonic() - started < 1.5  # one budget for the page, not one per case
    assert {r["id"] for r in rows} >= set(ids)
    monkeypatch.setattr(translation, "_translate", lambda text, s, t: f"[{t}] {text}")
    rows = client.get("/api/v1/queue", headers=rad.headers).json()["cases"]
    mine = [r for r in rows if r["id"] in ids]
    assert all(r["translations"]["clinical_question"]["lang"] == "en" for r in mine)
    assert sorted(r["image_count"] for r in mine) == [0, 0, 0, 7]  # summed per case, in one query


def test_text_messages_stay_within_two_billed_parts(make_user, monkeypatch):
    """With the body sentence and the case link, an Amharic text needed three parts, which the
    account's monthly SMS limit refused (FR-NTF-01): it now carries the title and the link."""
    import uuid

    from app.db import session_scope
    from app.models import Notification, User
    from app.services import notify

    assert notify.sms_parts("a" * 160) == 1 and notify.sms_parts("a" * 161) == 2
    assert (
        notify.sms_parts("ሀ" * 70) == 1
        and notify.sms_parts("ሀ" * 71) == 2
        and notify.sms_parts("ሀ" * 135) == 3
    )

    monkeypatch.setattr(get_settings(), "frontend_url", "https://tiragn.amplify.app")
    case_id = uuid.uuid4()
    link = f"https://tiragn.amplify.app/cases/{case_id}"
    am = Notification(
        title="የጉዳይ TRG-000038 ሪፖርት ዝግጁ ነው",
        body="የራዲዮሎጂ ሪፖርትዎ ተፈርሟል። ለማውረድ ወደ ጥራኝ ይግቡ።",
        case_id=case_id,
        channel="sms",
    )
    assert notify.sms_parts(f"{am.title}። {am.body} {link}") == 3
    assert notify.sms_text(am) == f"የጉዳይ TRG-000038 ሪፖርት ዝግጁ ነው። {link}"
    assert notify.sms_parts(notify.sms_text(am)) == 2
    en = Notification(
        title="Report ready for case TRG-000038",
        body="Your radiology report is signed. Sign in to download it.",
        case_id=case_id,
        channel="sms",
    )
    assert notify.sms_text(en) == f"{en.title}. {en.body} {link}"  # English still fits with the body

    sent: list[dict] = []

    class FakeSms:
        def send_text_message(self, **kw):
            sent.append(kw)
            return {"MessageId": "s-1"}

    monkeypatch.setattr(get_settings(), "notify_backend", "aws")
    monkeypatch.setattr(notify, "_sms", lambda: FakeSms())
    physician = make_user("physician")
    with session_scope() as db:
        user = db.get(User, physician.id)
        assert user is not None
        user.language, user.phone = "am", "+251911234567"
        rows = notify.notify(
            db,
            user,
            "report.critical",
            "CRITICAL result for case TRG-000038",
            "Our radiologist flagged a critical finding. Please review the report now.",
        )
        sms_id = next(r.id for r in rows if r.channel == "sms")
    with session_scope() as db:
        notify.deliver(db, sms_id)
    assert sent[0]["MessageBody"].startswith("አስቸኳይ ውጤት፦ ጉዳይ TRG-000038።")
    assert notify.sms_parts(sent[0]["MessageBody"]) <= 2
