"""Amazon S3: private bucket, presigned URLs of at most 15 minutes (FR-SEC-07).

Uploads are S3 multipart uploads whose parts the browser PUTs directly with presigned URLs
(FR-SUB-04). Small parts (5 MiB) and `list_parts` let a client on a 1 Mbps link resume after a
drop without starting again (NFR-04, AC-02). Completion lists the parts server-side, so the
browser cannot misreport what was uploaded.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings


@lru_cache
def _client(endpoint: str | None):  # noqa: ANN202
    s = get_settings()
    endpoint = endpoint or None
    cfg = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path" if endpoint else "virtual"},
        retries={"max_attempts": 3, "mode": "standard"},
    )
    return boto3.client("s3", region_name=s.aws_region, endpoint_url=endpoint, config=cfg)


def s3():  # noqa: ANN201
    return _client(get_settings().s3_endpoint_url)


def _presigner():  # noqa: ANN202
    s = get_settings()
    return _client(s.s3_public_endpoint_url or s.s3_endpoint_url)


def _expiry(seconds: int | None) -> int:
    return min(seconds or get_settings().presign_seconds, 900)


def create_multipart(key: str, content_type: str) -> str:
    resp = s3().create_multipart_upload(Bucket=get_settings().s3_bucket, Key=key, ContentType=content_type)
    return resp["UploadId"]


def part_count(size_bytes: int) -> int:
    part = get_settings().multipart_part_size
    return max(1, -(-size_bytes // part))


def presign_parts(key: str, upload_id: str, part_numbers: list[int]) -> dict[int, str]:
    bucket = get_settings().s3_bucket
    return {
        n: _presigner().generate_presigned_url(
            "upload_part",
            Params={"Bucket": bucket, "Key": key, "UploadId": upload_id, "PartNumber": n},
            ExpiresIn=_expiry(None),
        )
        for n in part_numbers
    }


def list_parts(key: str, upload_id: str) -> list[dict[str, Any]]:
    bucket = get_settings().s3_bucket
    parts: list[dict[str, Any]] = []
    marker = 0
    while True:
        resp = s3().list_parts(Bucket=bucket, Key=key, UploadId=upload_id, PartNumberMarker=marker)
        parts += [
            {"PartNumber": p["PartNumber"], "ETag": p["ETag"], "Size": p["Size"]}
            for p in resp.get("Parts", [])
        ]
        if not resp.get("IsTruncated"):
            return parts
        marker = resp["NextPartNumberMarker"]


def complete_multipart(key: str, upload_id: str) -> int:
    """Complete from the parts S3 actually holds; returns the object size."""
    parts = list_parts(key, upload_id)
    if not parts:
        raise ValueError("no parts uploaded")
    s3().complete_multipart_upload(
        Bucket=get_settings().s3_bucket,
        Key=key,
        UploadId=upload_id,
        MultipartUpload={"Parts": [{"PartNumber": p["PartNumber"], "ETag": p["ETag"]} for p in parts]},
    )
    return sum(int(p["Size"]) for p in parts)


def abort_multipart(key: str, upload_id: str) -> None:
    try:
        s3().abort_multipart_upload(Bucket=get_settings().s3_bucket, Key=key, UploadId=upload_id)
    except ClientError:
        pass


def presign_put(key: str, content_type: str) -> str:
    return _presigner().generate_presigned_url(
        "put_object",
        Params={"Bucket": get_settings().s3_bucket, "Key": key, "ContentType": content_type},
        ExpiresIn=_expiry(None),
    )


def presign_get(key: str, file_name: str | None = None, seconds: int | None = None) -> str:
    params: dict[str, Any] = {"Bucket": get_settings().s3_bucket, "Key": key}
    if file_name:
        safe = "".join(c for c in file_name if c.isalnum() or c in "._- ")[:120] or "download"
        params["ResponseContentDisposition"] = f'attachment; filename="{safe}"'
    return _presigner().generate_presigned_url("get_object", Params=params, ExpiresIn=_expiry(seconds))


def head(key: str) -> dict[str, Any] | None:
    try:
        return s3().head_object(Bucket=get_settings().s3_bucket, Key=key)
    except ClientError:
        return None


def read_range(key: str, length: int) -> bytes:
    resp = s3().get_object(Bucket=get_settings().s3_bucket, Key=key, Range=f"bytes=0-{length - 1}")
    return resp["Body"].read()


def get_stream(key: str):  # noqa: ANN201
    return s3().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"]


def put_bytes(key: str, data: bytes, content_type: str) -> None:
    s3().put_object(Bucket=get_settings().s3_bucket, Key=key, Body=data, ContentType=content_type)


def get_bytes(key: str) -> bytes:
    return s3().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"].read()


def delete(key: str) -> None:
    s3().delete_object(Bucket=get_settings().s3_bucket, Key=key)


def mark_ingested(key: str) -> None:
    """FR-DCM-05: a raw upload that is safely in the image store gets this tag; the bucket's
    lifecycle rule deletes tagged objects 7 days after upload (infra/lib/tiragn-stack.ts)."""
    s3().put_object_tagging(
        Bucket=get_settings().s3_bucket,
        Key=key,
        Tagging={"TagSet": [{"Key": "ingested", "Value": "true"}]},
    )
