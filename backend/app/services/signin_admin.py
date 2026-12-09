"""Amplify Gen 3 sign-in admin routes (<backend>/auth/admin/*), called as service_role.

The routes take an AWS SigV4 signature (signing name `amplifygen3`) from a principal with
`amplifygen3:Connect` on the branch, which every Tiragn Lambda role already has for the
database. Nothing here needs a key or a secret (aws-amplify skill, backend-sdk-admin.md).

Used for:
- FR-SEC-04: suspending a user bans the sign-in account and signs out every session; reactivating
  lifts the ban. The API also refuses a suspended user's token on every request (app.auth).
- FR-AUTH-05: whether a radiologist or admin has two-factor turned on, checked server-side.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any
from urllib.parse import urlencode

import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from app.config import get_settings

log = logging.getLogger("tiragn.signin_admin")
_cache: dict[str, tuple[bool | None, float]] = {}
_lock = threading.Lock()


class SigninAdminError(Exception):
    pass


def _request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    import boto3

    s = get_settings()
    url = f"{s.auth_base_url.rstrip('/')}/auth/admin{path}"
    data = json.dumps(body).encode() if body is not None else b""
    headers = {"content-type": "application/json"} if body is not None else {}
    creds = boto3.Session().get_credentials()
    if creds is None:
        raise SigninAdminError("no AWS credentials to sign the request")
    req = AWSRequest(method=method, url=url, data=data, headers=headers)
    SigV4Auth(creds.get_frozen_credentials(), "amplifygen3", s.aws_region).add_auth(req)
    try:
        resp = httpx.request(method, url, content=data, headers=dict(req.headers.items()), timeout=5)
    except httpx.HTTPError as exc:
        raise SigninAdminError(f"{type(exc).__name__}") from exc
    if resp.status_code >= 400:
        raise SigninAdminError(f"HTTP {resp.status_code}")
    return resp.json() if resp.content else {}


def enabled() -> bool:
    return get_settings().signin_admin_enabled


def ban(auth_user_id: str, reason: str) -> bool:
    """Refuse every sign-in for this account and sign out its sessions. False if it failed."""
    if not enabled():
        return False
    try:
        _request("POST", "/ban-user", {"userId": auth_user_id, "banReason": reason[:1024]})
        return True
    except SigninAdminError as exc:
        log.warning("sign-in ban failed", extra={"error": str(exc)})
        return False


def create_user(email: str, password: str, name: str) -> str:
    """Create a sign-in account and return its id (used for the judge tour's own accounts)."""
    out = _request("POST", "/create-user", {"email": email, "password": password, "name": name})
    user = out.get("user") or out
    if not user.get("id"):
        raise SigninAdminError("create-user returned no id")
    return str(user["id"])


def find_user(email: str) -> str | None:
    """The sign-in account id for this exact email, if there is one."""
    query = urlencode(
        {"searchField": "email", "searchValue": email, "searchOperator": "contains", "limit": 10}
    )
    out = _request("GET", f"/list-users?{query}")
    for user in out.get("users", []):
        if str(user.get("email", "")).lower() == email.lower():
            return str(user["id"])
    return None


def unban(auth_user_id: str) -> bool:
    if not enabled():
        return False
    try:
        _request("POST", "/unban-user", {"userId": auth_user_id})
        return True
    except SigninAdminError as exc:
        log.warning("sign-in unban failed", extra={"error": str(exc)})
        return False


def two_factor_enabled(auth_user_id: str) -> bool | None:
    """True or False from the sign-in service; None when it cannot say (not configured,
    unreachable, or the field is absent). Cached briefly per Lambda container."""
    if not enabled():
        return None
    now = time.monotonic()
    with _lock:
        hit = _cache.get(auth_user_id)
        if hit and hit[1] > now:
            return hit[0]
    try:
        user = (_request("GET", f"/get-user?id={auth_user_id}") or {}).get("user") or {}
        value = user.get("twoFactorEnabled")
        result = bool(value) if value is not None else None
    except SigninAdminError as exc:
        log.warning("two-factor lookup failed", extra={"error": str(exc)})
        result = None
    with _lock:
        # A "yes" rarely changes; a "no" is re-checked soon so turning it on takes effect fast.
        _cache[auth_user_id] = (result, now + (300 if result else 20))
    return result


def forget(auth_user_id: str) -> None:
    with _lock:
        _cache.pop(auth_user_id, None)


def set_password(auth_user_id: str, password: str) -> None:
    """Operator reset of a password (admin `setUserPassword`); sessions stay signed in."""
    _request("POST", "/set-user-password", {"userId": auth_user_id, "newPassword": password})


def verify_email(auth_user_id: str) -> bool:
    """Mark the account's email as confirmed, so an operator-made account can sign in. False if
    the sign-in service refused it (then use `aws amplifygen3 backend user edit --email-verified`)."""
    try:
        _request("POST", "/update-user", {"userId": auth_user_id, "data": {"emailVerified": True}})
        return True
    except SigninAdminError as exc:
        log.warning("email verification failed", extra={"error": str(exc)})
        return False


def turn_off_two_factor(auth_user_id: str) -> bool:
    """Turn two-factor sign-in off for an account (admin `updateUser`). Used only for the shared
    demo accounts, so that nobody can lock the others out. False if the service refused it."""
    try:
        _request("POST", "/update-user", {"userId": auth_user_id, "data": {"twoFactorEnabled": False}})
    except SigninAdminError as exc:
        log.warning("two-factor reset failed", extra={"error": str(exc)})
        return False
    forget(auth_user_id)
    return True
