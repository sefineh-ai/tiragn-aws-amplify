"""Authentication and role checks (FR-AUTH-03, FR-AUTH-05, FR-AUTH-06, FR-AUTH-08, FR-SEC-04).

Amplify Gen 3 sign-in issues 15-minute ES256 JWTs whose keys are published at
<backend>/auth/jwks; issuer and audience are the backend URL. The token carries only fixed
claims, so role and status come from public.users on every request, never from the client.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

import httpx
import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.errors import ApiError
from app.models import RadiologistProfile, User
from app.services import licenses

log = logging.getLogger("tiragn.auth")


@dataclass(frozen=True)
class Principal:
    """The verified sign-in identity, before the application profile is loaded."""

    sub: str
    email: str
    email_verified: bool
    name: str


@lru_cache
def _jwks_client(base_url: str, lifespan: int) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{base_url}/auth/jwks", cache_keys=True, lifespan=lifespan, timeout=5)


def verify_token(token: str) -> Principal:
    s = get_settings()
    try:
        key = _jwks_client(s.auth_base_url, s.auth_jwks_cache_seconds).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["ES256"],
            audience=s.auth_base_url,
            issuer=s.auth_base_url,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            leeway=10,
        )
    except jwt.ExpiredSignatureError as exc:
        raise ApiError(401, "token_expired", "Your session has expired. Please sign in again.") from exc
    except (jwt.PyJWTError, ValueError) as exc:
        raise ApiError(401, "invalid_token", "Sign-in token is not valid") from exc
    if not claims.get("email_verified"):  # FR-AUTH-02
        raise ApiError(403, "email_not_verified", "Please verify your email address first")
    return Principal(
        sub=str(claims["sub"]),
        email=str(claims.get("email", "")),
        email_verified=True,
        name=str(claims.get("name", "")),
    )


def bearer_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ApiError(401, "unauthorized", "Sign in required")
    return token.strip()


def get_principal(request: Request) -> Principal:
    return verify_token(bearer_token(request))


def get_current_user(
    principal: Principal = Depends(get_principal), db: Session = Depends(get_session)
) -> User:
    # Two-factor sign-in is optional for every role (FR-AUTH-05); when it is on, the sign-in
    # service asks for the code, and signing a report asks for it again (reauthenticate).
    user = db.scalar(select(User).where(User.auth_user_id == principal.sub))
    if user is None:
        raise ApiError(403, "onboarding_required", "Complete your profile to continue")
    if user.status != "active":
        raise ApiError(403, "account_suspended", "Your account is suspended")
    return user


def require_roles(*roles: str):
    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "forbidden", "Your role cannot do this")
        return user

    return _dep


def get_approved_radiologist(
    user: User = Depends(require_roles("radiologist")), db: Session = Depends(get_session)
) -> User:
    """FR-VER-02: no queue or case access until an administrator approves the radiologist."""
    profile = db.get(RadiologistProfile, user.id)
    if profile is None or profile.verification_status != "approved":
        raise ApiError(403, "radiologist_not_approved", "Your license is awaiting administrator approval")
    # FR-VER-04: only a license an administrator has checked counts, and an expired one stops
    # queue access at once, not only at the daily check.
    if licenses.valid(db, user.id) is None:
        waiting = licenses.awaiting_review(db, user.id, kind="license")
        if any(licenses.has_document(lic) for lic in waiting):
            raise ApiError(
                403, "license_pending", "Your renewed license is waiting for administrator approval."
            )
        if waiting:
            raise ApiError(
                403,
                "license_document_missing",
                "The scan of your renewed license did not upload. Add the license again with its scan.",
            )
        raise ApiError(403, "license_expired", "Your license has expired. Upload the renewed license.")
    return user


# --------------------------------------------------------------------------- re-authentication


class ReauthResult:
    def __init__(self, two_factor_enabled: bool) -> None:
        self.two_factor_enabled = two_factor_enabled


def reauthenticate(email: str, password: str, totp_code: str | None) -> ReauthResult:
    """FR-RPT-05: check the signer's password (and TOTP code) against Amplify sign-in.

    A throwaway session is created and signed out at once. A user with two-factor enabled gets
    `twoFactorRedirect`, and must then pass the TOTP code. This is also the one place the API can
    learn whether two-factor is on, so report signing enforces FR-AUTH-05 server-side.
    """
    s = get_settings()
    headers = {"apikey": s.auth_publishable_key, "origin": s.auth_trusted_origin}
    with httpx.Client(base_url=s.auth_base_url, headers=headers, timeout=10) as client:
        resp = client.post("/auth/sign-in/email", json={"email": email, "password": password})
        if resp.status_code == 429:
            raise ApiError(429, "rate_limited", "Too many attempts. Please wait a minute.")
        if resp.status_code >= 400:
            raise ApiError(403, "reauth_failed", "Password is not correct")
        data = resp.json() if resp.content else {}
        two_factor = bool(data.get("twoFactorRedirect"))
        try:
            if two_factor:
                if not totp_code:
                    raise ApiError(403, "totp_required", "Enter the code from your authenticator app")
                verify = client.post("/auth/two-factor/verify-totp", json={"code": totp_code})
                if verify.status_code >= 400:
                    raise ApiError(403, "reauth_failed", "Authenticator code is not correct")
        finally:
            client.post("/auth/sign-out")
    return ReauthResult(two_factor_enabled=two_factor)


def client_ip(request: Request) -> str | None:
    """The caller's address for the audit log (FR-AUD-01), from what AWS observed.

    On API Gateway, Mangum sets request.client from the request context's sourceIp. Behind the
    Lambda Web Adapter (the DICOMweb proxy) the client is local, and the address is the last
    X-Forwarded-For entry, the one AWS appended. The first entries are whatever the caller
    sent, so they are never trusted.
    """
    host = request.client.host if request.client else None
    if host and host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        return host
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip() or host
    return host
