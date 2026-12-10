"""Report signatures with AWS KMS (FR-SEC-12, FR-RPT-06).

At signing, the report's SHA-256 fingerprint is signed with an asymmetric KMS key (ECC_NIST_P256,
ECDSA_SHA_256). The private key never leaves KMS; the Lambda role may only call kms:Sign and
kms:GetPublicKey on that one key. Anyone can check a signature with the published public key
(GET /api/v1/verify/public-key), and the verification page does it on every visit.

When no key is configured (tests without KMS, local runs), reports are signed without a KMS
signature and the hash check alone applies.
"""

from __future__ import annotations

import base64
import logging
from functools import lru_cache

import boto3
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

from app.config import get_settings

log = logging.getLogger("tiragn.signing")

ALGORITHM = "ECDSA_SHA_256"


def _kms():  # noqa: ANN202
    return boto3.client("kms", region_name=get_settings().aws_region)


def key_id() -> str:
    return get_settings().report_signing_key_id


def sign_digest(sha256_hex: str) -> tuple[str | None, str | None]:
    """Sign a hex SHA-256 digest. Returns (base64 DER signature, key ARN), or (None, None) when
    no key is configured."""
    kid = key_id()
    if not kid:
        return None, None
    resp = _kms().sign(
        KeyId=kid, Message=bytes.fromhex(sha256_hex), MessageType="DIGEST", SigningAlgorithm=ALGORITHM
    )
    return base64.b64encode(resp["Signature"]).decode(), resp["KeyId"]


@lru_cache(maxsize=8)
def public_key_der(kid: str) -> bytes:
    return bytes(_kms().get_public_key(KeyId=kid)["PublicKey"])


def public_key_pem(kid: str) -> str:
    key = serialization.load_der_public_key(public_key_der(kid))
    return key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()


def verify(sha256_hex: str, signature_b64: str | None, kid: str | None) -> bool | None:
    """True or False for a signed fingerprint; None when there is no signature to check. The
    check runs here with the public key, not by asking KMS, exactly as any outsider would."""
    if not signature_b64 or not kid:
        return None
    try:
        key = serialization.load_der_public_key(public_key_der(kid))
        assert isinstance(key, ec.EllipticCurvePublicKey)
        key.verify(
            base64.b64decode(signature_b64),
            bytes.fromhex(sha256_hex),
            ec.ECDSA(utils.Prehashed(hashes.SHA256())),
        )
        return True
    except InvalidSignature:
        log.error("report.signature_invalid", extra={"alert": "report_hash_mismatch"})
        return False
