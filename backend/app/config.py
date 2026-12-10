"""Runtime configuration from environment variables.

Deployed Lambdas get these from the CDK stack in infra/; tests set them in tests/conftest.py.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TIRAGN_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "preview", "production"] = "local"
    aws_region: str = "eu-north-1"

    # Database: "password" for the local stack, "iam" for the deployed Amplify relay.
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "amplify"
    db_user: str = "amplify_admin"
    db_auth: Literal["password", "iam"] = "password"
    db_password: str = Field(default="", repr=False)
    db_sslmode: str = "disable"
    # The relay token must be minted in a region our SCP allows (CLI default us-east-2 is denied).
    db_token_region: str = "eu-north-1"

    # Amplify Gen 3 sign-in (FR-AUTH-03): JWT verified against the backend's JWKS.
    auth_base_url: str = "http://localhost:3001"
    auth_publishable_key: str = Field(default="hpk_v1.local", repr=False)
    auth_trusted_origin: str = "http://localhost:5173"
    auth_jwks_cache_seconds: int = 3600
    # Sign-in admin routes (SigV4): ban on suspend, server-side two-factor check. On in AWS.
    signin_admin_enabled: bool = False

    # Files (FR-SUB-04, FR-SEC-07)
    s3_bucket: str = "tiragn-local"
    s3_endpoint_url: str | None = None  # only for tests or a custom endpoint; empty on AWS
    s3_public_endpoint_url: str | None = None  # browser-reachable endpoint for presigned URLs
    presign_seconds: int = 900  # 15 minutes, FR-NTF-02
    multipart_part_size: int = 5 * 1024 * 1024  # 5 MiB: small parts resume well on 1 Mbps links

    # Queues
    sqs_endpoint_url: str | None = None  # ElasticMQ locally
    ingest_queue_url: str = ""
    pdf_queue_url: str = ""
    notify_queue_url: str = ""

    # Timers (EventBridge Scheduler)
    scheduler_backend: Literal["eventbridge", "none"] = "none"
    scheduler_group: str = "tiragn"
    scheduler_target_arn: str = ""  # the timer Lambda
    scheduler_role_arn: str = ""

    # Imaging
    dicomweb_backend: Literal["healthimaging", "orthanc"] = "orthanc"
    orthanc_url: str = "http://localhost:8042"
    orthanc_username: str = "tiragn"
    # SSM Parameter Store SecureString holding Orthanc's password (written by the server at first boot)
    orthanc_password_parameter: str = ""
    healthimaging_region: str = "eu-west-1"
    healthimaging_datastore_id: str = ""

    # Notifications
    notify_backend: Literal["aws", "log"] = "log"
    ses_from_address: str = "no-reply@example.com"
    sms_origination_identity: str = ""
    frontend_url: str = "http://localhost:5173"

    # Real time (API Gateway WebSocket management endpoint)
    websocket_endpoint_url: str = ""

    # Demo: what "Ethiopian time" means for the dashboard and coverage bar.
    clinical_timezone: str = "Africa/Addis_Ababa"
    # FR-SEC-12: asymmetric AWS KMS key (ECC_NIST_P256) that signs each report fingerprint; empty = none.
    report_signing_key_id: str = ""
    # FR-WEB-11: Amazon Translate between Amharic and English ("aws"), or "none" to switch it off.
    translate_backend: str = "aws"


@lru_cache
def get_settings() -> Settings:
    return Settings()
