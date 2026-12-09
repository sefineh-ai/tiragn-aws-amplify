"""Operator commands on the Ingest Lambda: list administrators, create the first one."""

from __future__ import annotations

from sqlalchemy import text

from jobs import ingest


def test_list_and_create_admin(engine, monkeypatch, make_user):
    from app.services import signin_admin

    def fake_create(email, pw, name):  # the sign-in service writes its own auth."user" row
        with engine.begin() as c:
            c.execute(
                text('insert into auth."user"(id, email) values (:s, :e)'),
                {"s": "auth-new-admin", "e": email},
            )
        return "auth-new-admin"

    monkeypatch.setattr(signin_admin, "find_user", lambda email: None)
    monkeypatch.setattr(signin_admin, "create_user", fake_create)
    make_user("admin")
    before = ingest.handler({"ops": "list_admins"}, None)["admins"]
    out = ingest.handler({"ops": "create_admin", "email": "Ops@Example.test", "name": "Ops Admin"}, None)
    assert out["email"] == "ops@example.test" and len(out["password"]) >= 20
    after = ingest.handler({"ops": "list_admins"}, None)["admins"]
    assert len(after) == len(before) + 1 and "password" not in str(after)
    with engine.connect() as c:
        role = c.execute(text("select role from users where email = 'ops@example.test'")).scalar()
    assert role == "admin"
    again = ingest.handler({"ops": "create_admin", "email": "ops@example.test", "name": "Ops Admin"}, None)
    assert "error" in again


def test_unknown_operator_command():
    assert "error" in ingest.handler({"ops": "drop_everything"}, None)


def test_create_admin_with_given_password(engine, monkeypatch):
    from app.services import signin_admin

    seen = {}

    def fake_create(email, pw, name):
        seen["pw"] = pw
        with engine.begin() as c:
            c.execute(
                text('insert into auth."user"(id, email) values (:s, :e)'), {"s": "auth-given", "e": email}
            )
        return "auth-given"

    monkeypatch.setattr(signin_admin, "find_user", lambda email: None)
    monkeypatch.setattr(signin_admin, "create_user", fake_create)
    short = ingest.handler(
        {"ops": "create_admin", "email": "a@x.test", "name": "A", "password": "short"}, None
    )
    assert "error" in short
    out = ingest.handler(
        {"ops": "create_admin", "email": "a@x.test", "name": "A", "password": "a-long-enough-pass"}, None
    )
    assert out["password"] == seen["pw"] == "a-long-enough-pass"
