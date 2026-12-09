"""DICOMweb client for Orthanc on our EC2 server (HTTPS + basic auth) or AWS HealthImaging (SigV4).

Only server code uses this: the browser never calls HealthImaging and never holds AWS
credentials (FR-SEC-06). The proxy streams responses; nothing here buffers a whole study.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from app.config import get_settings

FORWARD_HEADERS = {"accept", "range", "if-none-match"}


def base_url() -> str:
    s = get_settings()
    if s.dicomweb_backend == "healthimaging":
        return (
            f"https://dicom-medical-imaging.{s.healthimaging_region}.amazonaws.com"
            f"/datastore/{s.healthimaging_datastore_id}"
        )
    return f"{s.orthanc_url.rstrip('/')}/dicom-web"


@lru_cache
def _credentials():  # noqa: ANN202
    import boto3

    return boto3.Session().get_credentials()


def _sign(method: str, url: str, headers: dict[str, str], body: bytes | None = None) -> dict[str, str]:
    s = get_settings()
    if s.dicomweb_backend != "healthimaging":
        return headers
    req = AWSRequest(method=method, url=url, data=body or b"", headers=headers)
    SigV4Auth(_credentials().get_frozen_credentials(), "medical-imaging", s.healthimaging_region).add_auth(
        req
    )
    return dict(req.headers.items())


@lru_cache
def _orthanc_auth() -> httpx.BasicAuth | None:
    """Orthanc's password lives in SSM Parameter Store; it is read once per Lambda container."""
    s = get_settings()
    if s.dicomweb_backend != "orthanc" or not s.orthanc_password_parameter:
        return None
    import boto3

    value = boto3.client("ssm", region_name=s.aws_region).get_parameter(
        Name=s.orthanc_password_parameter, WithDecryption=True
    )["Parameter"]["Value"]
    return httpx.BasicAuth(s.orthanc_username, value)


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(30.0, read=120.0), auth=_orthanc_auth())


def stream_get(path: str, query: str, headers: dict[str, str]) -> tuple[int, dict[str, str], Iterator[bytes]]:
    """GET <base>/<path>?<query>, signed, returning status, headers and a byte iterator."""
    url = f"{base_url()}/{path.lstrip('/')}" + (f"?{query}" if query else "")
    fwd = {k: v for k, v in headers.items() if k.lower() in FORWARD_HEADERS}
    client = _client()
    req = client.build_request("GET", url, headers=_sign("GET", url, fwd))
    resp = client.send(req, stream=True)
    out_headers = {
        k: v for k, v in resp.headers.items() if k.lower() in {"content-type", "content-length", "etag"}
    }

    def body() -> Iterator[bytes]:
        try:
            yield from resp.iter_bytes(chunk_size=64 * 1024)
        finally:
            resp.close()
            client.close()

    return resp.status_code, out_headers, body()


def stow(dicom_parts: list[bytes]) -> httpx.Response:
    """STOW-RS: store instances (multipart/related; type=application/dicom)."""
    boundary = "tiragn-stow-boundary"
    chunks: list[bytes] = []
    for part in dicom_parts:
        chunks += [f"--{boundary}\r\nContent-Type: application/dicom\r\n\r\n".encode(), part, b"\r\n"]
    chunks.append(f"--{boundary}--\r\n".encode())
    body = b"".join(chunks)
    url = f"{base_url()}/studies"
    headers = {
        "Content-Type": f'multipart/related; type="application/dicom"; boundary={boundary}',
        "Accept": "application/dicom+json",
    }
    with _client() as client:
        return client.post(url, content=body, headers=_sign("POST", url, headers, body))


def qido_studies(study_uid: str) -> list[dict]:
    url = f"{base_url()}/studies?StudyInstanceUID={study_uid}"
    headers = {"Accept": "application/dicom+json"}
    with _client() as client:
        resp = client.get(url, headers=_sign("GET", url, headers))
    if resp.status_code == 204 or not resp.content:
        return []
    resp.raise_for_status()
    return resp.json()
