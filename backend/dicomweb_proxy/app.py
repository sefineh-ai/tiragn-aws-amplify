"""DICOMweb proxy (SRS 6.5, FR-VIEW-01, FR-SEC-01, FR-SEC-02, FR-SEC-06).

The OHIF viewer talks only to this proxy, never to AWS HealthImaging. For every request it:
1. verifies the Amplify sign-in JWT,
2. resolves the StudyInstanceUID to its case and runs the per-case access check
   (claiming or reporting radiologist, or admin; case owners never see the images, FR-VIEW-05),
3. signs the call to HealthImaging with SigV4 using the Lambda's IAM role, and
4. streams the response back without buffering the study.

Runs on Lambda behind a function URL in RESPONSE_STREAM mode via the AWS Lambda Web Adapter
(Python Lambdas cannot stream natively), and under uvicorn locally.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import parse_qsl, urlencode

from sqlalchemy import select
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from app import audit
from app.access import Relation, relations
from app.auth import bearer_token, client_ip, verify_token
from app.config import get_settings
from app.db import session_scope
from app.errors import ApiError
from app.logging import configure_logging
from app.models import Case, CaseStudy, User
from app.services import dicomweb

configure_logging()
log = logging.getLogger("tiragn.dicomweb")

UID = re.compile(r"^[0-9]+(\.[0-9]+)*$")
_U = r"[0-9]+(?:\.[0-9]+)*"
# Only the DICOMweb resources the viewers use (OHIF and the quick viewer), including an
# instance's bulk data by tag path. Anything else (".." segments, other Orthanc REST routes) is
# refused before a request leaves the proxy with the server's credentials.
PATH = re.compile(
    rf"^studies(?:/{_U}(?:/(?:metadata|rendered|thumbnail|series(?:/{_U}(?:/(?:metadata|rendered|thumbnail"
    rf"|instances(?:/{_U}(?:/(?:metadata|rendered|thumbnail|frames/[0-9]+(?:,[0-9]+)*(?:/rendered)?"
    rf"|bulk/[0-9A-Fa-f]{{8}}(?:/[0-9]+/[0-9A-Fa-f]{{8}})*))?)?))?)?))?)?$"
)
QUERY_KEYS = {"includefield", "limit", "offset", "quality", "window", "viewport"}
VIEWERS = {
    Relation.CLAIMING_RADIOLOGIST,
    Relation.REPORTING_RADIOLOGIST,
    Relation.ADMIN,
}  # FR-VIEW-05: case owners (submitter, referring physician) do not view the images


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": None}}, status_code=status)


def _study_uid(request: Request) -> str | None:
    parts = request.path_params.get("rest", "").strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "studies" and parts[1]:
        return parts[1]
    asked = request.query_params.getlist("StudyInstanceUID")
    return asked[0] if len(asked) == 1 else None


def _query(request: Request, rest: str, uid: str) -> str:
    """Forward only known parameters; a study search is pinned to the one study checked."""
    items = [(k, v) for k, v in parse_qsl(request.url.query) if k in QUERY_KEYS]
    if rest == "studies":
        items.insert(0, ("StudyInstanceUID", uid))
    return urlencode(items)


async def proxy(request: Request) -> Response:
    principal = None
    if request.headers.get("authorization", "").strip():
        try:
            principal = verify_token(bearer_token(request))
        except ApiError as exc:
            return _error(exc.status, exc.code, exc.message)
    rest = request.path_params.get("rest", "").strip("/")
    if not PATH.match(rest) or any(len(seg) > 64 for seg in rest.split("/")):
        return _error(404, "not_found", "Only DICOMweb study resources are served")
    if rest == "studies" and not request.query_params.getlist("StudyInstanceUID"):
        # Open searches (OHIF's "prior studies" by patient ID) would reach other patients'
        # studies: answer with an empty result, never pass them on (FR-SEC-02).
        return JSONResponse([], media_type="application/dicom+json")
    uid = _study_uid(request)
    if not uid or not UID.match(uid) or len(uid) > 64:
        return _error(400, "study_required", "A valid StudyInstanceUID is required")

    # The public tour's studies are served to everyone, signed in or not: a signed-in person
    # (any role) opening the tour must see the same images as a visitor. A bad token was
    # already refused above. Every other study needs a signed-in person with access.
    with session_scope() as db:
        tour_study = db.scalar(
            select(CaseStudy)
            .join(Case, Case.id == CaseStudy.case_id)
            .where(
                CaseStudy.study_instance_uid == uid,
                CaseStudy.ingest_status == "imported",
                Case.tour_key.is_not(None),
            )
            .limit(1)
        )
        tour_image_set = tour_study.image_set_id if tour_study is not None else None
    if tour_study is not None:
        return await _forward(request, rest, uid, tour_image_set)
    if principal is None:
        return _error(401, "unauthorized", "Sign in required")

    with session_scope() as db:
        user = db.scalar(select(User).where(User.auth_user_id == principal.sub))
        if user is None or user.status != "active":
            return _error(403, "forbidden", "No access")
        # The same study can belong to more than one case (sent twice, or for a second
        # opinion): access to any of them is access to the images.
        studies = db.scalars(
            select(CaseStudy).where(
                CaseStudy.study_instance_uid == uid, CaseStudy.ingest_status == "imported"
            )
        ).all()
        study, case, rel = None, None, set()
        for candidate in studies:
            c = db.get(Case, candidate.case_id)
            r = relations(db, user, c) if c else set()
            if study is None or r & VIEWERS:
                study, case, rel = candidate, c, r
            if r & VIEWERS:
                break
        is_frame = "/frames/" in rest or rest.endswith("/rendered")
        if not (rel & VIEWERS):
            audit.record(
                db,
                user.id,
                "access.denied",
                case_id=case.id if case else None,
                target_type="study",
                target_id=uid,
                ip=client_ip(request),
                details={"attempted": "image.access"},
            )
            return _error(403, "forbidden", "You do not have access to this study")
        if not is_frame:  # FR-AUD-01: one entry per study/series request, not per frame
            audit.record(
                db,
                user.id,
                "image.accessed",
                case_id=case.id,
                target_type="study",
                target_id=uid,
                ip=client_ip(request),
                details={"path": rest[:200]},
            )
        image_set_id = study.image_set_id if study else None
    return await _forward(request, rest, uid, image_set_id)


async def _forward(request: Request, rest: str, uid: str, image_set_id: str | None) -> Response:
    query = _query(request, rest, uid)
    if get_settings().dicomweb_backend == "healthimaging" and image_set_id and "imageSetId=" not in query:
        query = f"{query}&imageSetId={image_set_id}" if query else f"imageSetId={image_set_id}"
    try:
        status, headers, body = dicomweb.stream_get(rest, query, dict(request.headers))
    except Exception:  # noqa: BLE001
        log.exception("dicomweb upstream error", extra={"study": uid})
        return _error(502, "upstream_error", "The image store did not respond")
    headers["cache-control"] = "private, max-age=3600"
    return StreamingResponse(body, status_code=status, headers=headers)


async def health(_: Request) -> Response:
    return JSONResponse({"status": "ok"})


s = get_settings()
app = Starlette(
    routes=[
        Route("/health", health),
        Route("/dicomweb/{rest:path}", proxy, methods=["GET"]),
    ],
    middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=[s.frontend_url],
            allow_origin_regex=r"https://([a-z0-9-]+--)?tiragn\.amplify\.app",
            allow_methods=["GET"],
            allow_headers=["authorization", "accept", "range"],
            max_age=600,
        )
    ],
)
