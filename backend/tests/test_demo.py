"""Shared demo accounts for judges: created and restored by an operator command, usable like any
account, and unable to change anything that would lock out the others sharing them."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from conftest import queued_case, token
from sqlalchemy import select, text

from app import db as dbm
from app.models import License, Notification, RadiologistProfile, User
from app.services import demo, licenses, notify, operator, signin_admin, storage

PASSWORD = "shared-demo-Password-1"


@pytest.fixture
def accounts(engine, monkeypatch):
    calls: dict[str, list] = {"set_password": [], "verify": []}

    def create_user(email, password, name):
        sub = f"auth-{uuid.uuid4().hex[:12]}"
        with engine.begin() as c:
            c.execute(text('insert into auth."user"(id, email) values (:s, :e)'), {"s": sub, "e": email})
        return sub

    monkeypatch.setattr(signin_admin, "create_user", create_user)
    monkeypatch.setattr(signin_admin, "find_user", lambda email: None)
    monkeypatch.setattr(signin_admin, "set_password", lambda sub, pw: calls["set_password"].append(sub))
    monkeypatch.setattr(signin_admin, "unban", lambda sub: True)
    monkeypatch.setattr(signin_admin, "verify_email", lambda sub: calls["verify"].append(sub) or True)
    with dbm.session_scope() as db:
        out = operator.run(db, {"ops": "demo_accounts", "password": PASSWORD})
    assert out["accounts"] == [spec["email"] for spec in demo.ACCOUNTS.values()]
    with dbm.session_scope() as db:
        users = {u.role: (u.id, u.auth_user_id, u.email) for u in db.scalars(select(User))}
    return users, calls


def headers(users, role):
    _, sub, email = users[role]
    return {"authorization": f"Bearer {token(sub, email)}"}


def test_operator_creates_usable_accounts_and_running_it_again_resets_them(accounts):
    users, calls = accounts
    assert set(users) == {"admin", "radiologist", "physician"}
    rid = users["radiologist"][0]
    with dbm.session_scope() as db:
        prof = db.get(RadiologistProfile, rid)
        assert prof is not None and prof.verification_status == "approved"
        assert licenses.valid(db, rid) is not None and licenses.has_cv(db, rid)
        for lic in db.scalars(select(License).where(License.radiologist_id == rid)):
            assert lic.document_s3_key and storage.get_bytes(lic.document_s3_key).startswith(b"%PDF-")
        prof.verification_status = "expired"  # as if something had changed it
        out = operator.run(db, {"ops": "demo_accounts", "password": PASSWORD})
    assert len(out["accounts"]) == 3 and len(calls["set_password"]) == 3
    with dbm.session_scope() as db:
        prof = db.get(RadiologistProfile, rid)
        assert prof is not None and prof.verification_status == "approved"
        assert db.scalar(select(text("count(*)")).select_from(User)) == 3


def test_short_password_is_refused(engine):
    with dbm.session_scope() as db:
        assert "error" in operator.run(db, {"ops": "demo_accounts", "password": "short"})


def test_shared_accounts_cannot_lock_out_the_others(client, accounts, make_user):
    users, _ = accounts
    other = make_user("physician")
    me = client.get("/api/v1/me", headers=headers(users, "admin"))
    assert me.status_code == 200 and me.json()["shared"] is True

    refused = [
        client.patch("/api/v1/me", json={"full_name": "Someone else"}, headers=headers(users, "physician")),
        client.post(
            f"/api/v1/admin/users/{other.id}/suspend",
            json={"reason": "testing suspension"},
            headers=headers(users, "admin"),
        ),
        client.put("/api/v1/admin/settings", json={"values": {}}, headers=headers(users, "admin")),
        client.put(
            "/api/v1/radiologists/me/availability",
            json={"timezone": "Africa/Addis_Ababa", "windows": [], "unavailable": []},
            headers=headers(users, "radiologist"),
        ),
    ]
    for r in refused:
        assert r.status_code == 403 and r.json()["error"]["code"] == "shared_account", r.text

    # An ordinary account is not affected.
    ok = client.patch("/api/v1/me", json={"full_name": "Dr. New Name"}, headers=other.headers)
    assert ok.status_code == 200 and ok.json()["shared"] is False


def test_shared_accounts_do_the_real_work(client, accounts):
    users, _ = accounts
    from conftest import Actor

    _, sub, email = users["physician"]
    physician = Actor(users["physician"][0], sub, email, "physician")
    case = queued_case(client, physician)
    claim = client.post(f"/api/v1/cases/{case['id']}/claim", headers=headers(users, "radiologist"))
    assert claim.status_code in (200, 201), claim.text


def test_shared_accounts_get_in_app_notifications_only(accounts):
    users, _ = accounts
    with dbm.session_scope() as db:
        user = db.get(User, users["physician"][0])
        assert user is not None
        notify.notify(db, user, "report.critical", "Critical result", "Open the case.")
        channels = set(db.scalars(select(Notification.channel).where(Notification.user_id == user.id)))
    assert channels == {"in_app"}


def test_two_factor_turned_on_behind_the_apps_back_is_turned_off_again(accounts, make_user, monkeypatch):
    users, _ = accounts
    other = make_user("physician")
    on = {users["admin"][1], users["physician"][1], other.sub}  # two shared accounts and a real one
    turned_off: list[str] = []
    monkeypatch.setattr(signin_admin, "enabled", lambda: True)
    monkeypatch.setattr(signin_admin, "two_factor_enabled", lambda sub: sub in on)
    monkeypatch.setattr(
        signin_admin, "turn_off_two_factor", lambda sub: turned_off.append(sub) or on.discard(sub) or True
    )

    from jobs import timers

    assert timers.handler({"timer": "sweep"}, None)["demo_two_factor_reset"] == 2
    assert set(turned_off) == {users["admin"][1], users["physician"][1]}  # the real account keeps it
    assert "demo_two_factor_reset" not in timers.handler({"timer": "sweep"}, None)

    on.add(users["radiologist"][1])
    monkeypatch.setattr(signin_admin, "turn_off_two_factor", lambda sub: False)
    assert timers.handler({"timer": "sweep"}, None)["demo_two_factor_reset"] == -1


def test_end_to_end_test_has_its_own_accounts_outside_coverage(accounts, monkeypatch):
    """The browser test's cases never land in the judges' demo accounts, and its radiologist
    (no shifts) never counts toward coverage or gets queue alerts. Refused in production."""
    from app.config import get_settings
    from app.models import AvailabilityWindow
    from app.services import coverage

    with dbm.session_scope() as db:
        out = operator.run(db, {"ops": "test_accounts", "password": PASSWORD})
    assert out == {"accounts": ["e2e-radiologist@tiragn.com.et", "e2e-physician@tiragn.com.et"]}
    with dbm.session_scope() as db:
        rad = db.scalars(select(User).where(User.email == "e2e-radiologist@tiragn.com.et")).one()
        prof = db.get(RadiologistProfile, rad.id)
        assert prof is not None and prof.verification_status == "approved"
        windows = db.scalars(
            select(AvailabilityWindow).where(AvailabilityWindow.radiologist_id == rad.id)
        ).all()
        assert windows == [] and rad.id not in {r.user_id for r in coverage.on_duty(db)}
        assert not demo.is_demo(rad)  # its own account, not one of the shared ones
    monkeypatch.setattr(get_settings(), "environment", "production")
    with dbm.session_scope() as db:
        assert operator.run(db, {"ops": "test_accounts", "password": PASSWORD}) == {
            "error": "test accounts are for preview only"
        }


def test_video_accounts_tell_the_story_from_new_york(accounts, monkeypatch):
    """The demo video's accounts: our radiologist in New York, on duty through the Ethiopian night
    with a US license, and a physician in Addis Ababa who uses Tiragn in Amharic and gets the text
    message on the given phone. Refused in production and with a malformed phone."""
    from app.config import get_settings
    from app.services import coverage

    with dbm.session_scope() as db:
        out = operator.run(db, {"ops": "video_accounts", "password": PASSWORD, "phone": "+251911234567"})
    assert out == {
        "accounts": ["video-radiologist@tiragn.com.et", "video-physician@tiragn.com.et"],
        "physician_phone_set": True,
    }
    with dbm.session_scope() as db:
        rad = db.scalars(select(User).where(User.email == "video-radiologist@tiragn.com.et")).one()
        doc = db.scalars(
            select(License).where(License.radiologist_id == rad.id, License.kind == "license")
        ).one()
        assert (rad.full_name, rad.timezone) == ("Dr. Rachel Morgan", "America/New_York")
        assert (doc.country, doc.issuing_authority) == ("US", "New York State Education Department")
        two_am = datetime(2026, 12, 11, 23, 0, tzinfo=UTC)  # 02:00 in Addis Ababa, 18:00 in New York
        assert rad.id in {r.user_id for r in coverage.on_duty(db, two_am)}
        doc_ = db.scalars(select(User).where(User.email == "video-physician@tiragn.com.et")).one()
        assert (doc_.full_name, doc_.language, doc_.phone) == ("Dr. Selam Getachew", "am", "+251911234567")
    with dbm.session_scope() as db:
        assert "error" in operator.run(db, {"ops": "video_accounts", "password": PASSWORD, "phone": "0911"})
    monkeypatch.setattr(get_settings(), "environment", "production")
    with dbm.session_scope() as db:
        assert operator.run(db, {"ops": "video_accounts", "password": PASSWORD}) == {
            "error": "video accounts are for preview only"
        }


def test_seeded_accounts_never_get_email(accounts, make_user):
    """Seeded addresses (tour, test, video) have no inbox: email would only bounce and hurt the
    sending reputation. Text messages still go to a seeded account that has a phone."""
    users, _ = accounts
    real = make_user("physician")
    with dbm.session_scope() as db:
        seeded = db.get(User, users["physician"][0])
        assert seeded is not None
        seeded.email = demo.VIDEO_ACCOUNTS["physician"]["email"]  # a seeded, non-judge account
        seeded.phone = "+251911000001"
        db.flush()
        notify.notify(db, seeded, "report.critical", "Critical result", "Open the case.")
        person = db.get(User, real.id)
        assert person is not None
        notify.notify(db, person, "report.critical", "Critical result", "Open the case.")
        seeded_channels = set(
            db.scalars(select(Notification.channel).where(Notification.user_id == seeded.id))
        )
        real_channels = set(db.scalars(select(Notification.channel).where(Notification.user_id == real.id)))
    assert seeded_channels == {"in_app", "sms"}
    assert real_channels == {"in_app", "sms", "email"}
    from app.services import tour

    assert {s["email"] for s in tour.ACCOUNTS.values()} <= demo.sample_emails()


def test_shared_administrator_cannot_see_real_peoples_contact_details(client, accounts, make_user):
    """Its password is public: a real person's email, phone and IP address stay hidden from it."""
    users, _ = accounts
    person = make_user("physician")
    rows = client.get("/api/v1/admin/users", headers=headers(users, "admin")).json()
    by_id = {r["id"]: r for r in rows}
    assert by_id[str(person.id)]["email"] == demo.HIDDEN and by_id[str(person.id)]["phone"] is None
    assert by_id[str(users["physician"][0])]["email"] == users["physician"][2]  # seeded: shown
    # Searching by email would reveal who has an account: the shared account searches names only.
    found = client.get("/api/v1/admin/users", params={"q": person.email}, headers=headers(users, "admin"))
    assert found.json() == []
    # The audit log carries no IP address for it.
    client.get("/api/v1/me", headers=person.headers)
    with dbm.session_scope() as db:
        from app import audit

        audit.record(db, person.id, "test.action", ip="198.51.100.7")
    log = client.get("/api/v1/admin/audit", headers=headers(users, "admin")).json()
    assert log and all(r["ip_address"] is None for r in log)

    # A real administrator still sees everything.
    admin = make_user("admin")
    rows = client.get("/api/v1/admin/users", headers=admin.headers).json()
    assert {r["id"]: r for r in rows}[str(person.id)]["email"] == person.email
    log = client.get("/api/v1/admin/audit", headers=admin.headers).json()
    assert any(r["ip_address"] == "198.51.100.7" for r in log)
