"""SQLAlchemy 2.0 models mirroring frontend/migrations/*.sql (the schema's source of truth).

Server defaults (ids, timestamps, case numbers) come from the database, so every insert is
flushed and refreshed rather than computed in Python.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Uid = UUID(as_uuid=True)


class Base(DeclarativeBase):
    pass


class _Stamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uid, primary_key=True, server_default=text("gen_random_uuid()"))


class User(_Stamps, Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    auth_user_id: Mapped[str] = mapped_column(Text, unique=True)
    email: Mapped[str] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    timezone: Mapped[str] = mapped_column(Text, server_default="UTC")
    language: Mapped[str] = mapped_column(Text, server_default="en")  # FR-WEB-10: "en" or "am"


class RadiologistProfile(_Stamps, Base):
    __tablename__ = "radiologist_profiles"
    user_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"), primary_key=True)
    country: Mapped[str] = mapped_column(Text)
    subspecialties: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    modalities: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    verification_status: Mapped[str] = mapped_column(Text, server_default="pending")
    verified_by: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("users.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    available_now: Mapped[bool | None] = mapped_column(Boolean)
    escalation_opt_in: Mapped[bool] = mapped_column(Boolean, server_default="false")


class License(_Stamps, Base):
    __tablename__ = "licenses"
    id: Mapped[uuid.UUID] = _pk()
    radiologist_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(Text, server_default="license")  # license | qualification | cv
    title: Mapped[str | None] = mapped_column(Text)  # a qualification's name, e.g. "MSc Radiology"
    license_number: Mapped[str | None] = mapped_column(Text)
    issuing_authority: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    expires_on: Mapped[date | None] = mapped_column(Date)
    document_s3_key: Mapped[str | None] = mapped_column(Text)
    expiry_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("users.id"))
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    declined_reason: Mapped[str | None] = mapped_column(Text)


class AvailabilityWindow(_Stamps, Base):
    __tablename__ = "availability_windows"
    id: Mapped[uuid.UUID] = _pk()
    radiologist_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    weekday: Mapped[int] = mapped_column(SmallInteger)
    start_local: Mapped[time] = mapped_column(Time)
    end_local: Mapped[time] = mapped_column(Time)
    timezone: Mapped[str] = mapped_column(Text)


class UnavailableDate(_Stamps, Base):
    __tablename__ = "unavailable_dates"
    id: Mapped[uuid.UUID] = _pk()
    radiologist_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)


class Case(_Stamps, Base):
    __tablename__ = "cases"
    id: Mapped[uuid.UUID] = _pk()
    case_number: Mapped[str] = mapped_column(
        Text, server_default=text("'TRG-' || lpad(nextval('public.case_number_seq')::text, 6, '0')")
    )
    submitter_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    referring_physician_id: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("users.id"))
    patient_name: Mapped[str] = mapped_column(Text)
    patient_sex: Mapped[str] = mapped_column(Text)
    patient_dob: Mapped[date | None] = mapped_column(Date)
    modality: Mapped[str] = mapped_column(Text)
    body_part: Mapped[str] = mapped_column(Text)
    subspecialty: Mapped[str | None] = mapped_column(Text)
    clinical_history: Mapped[str] = mapped_column(Text, server_default="")
    clinical_question: Mapped[str] = mapped_column(Text, server_default="")
    priority: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    target_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tour_key: Mapped[str | None] = mapped_column(Text)  # set only on public judge-tour cases


class CaseStatusHistory(_Stamps, Base):
    __tablename__ = "case_status_history"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"))
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(Text)


class CaseStudy(_Stamps, Base):
    __tablename__ = "case_studies"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"))
    datastore_id: Mapped[str | None] = mapped_column(Text)
    image_set_id: Mapped[str | None] = mapped_column(Text)
    study_instance_uid: Mapped[str] = mapped_column(Text)
    series_count: Mapped[int] = mapped_column(Integer, server_default="0")
    instance_count: Mapped[int] = mapped_column(Integer, server_default="0")
    ingest_status: Mapped[str] = mapped_column(Text, server_default="pending")
    ingest_error: Mapped[str | None] = mapped_column(Text)


class CaseFile(_Stamps, Base):
    __tablename__ = "case_files"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"))
    kind: Mapped[str] = mapped_column(Text)
    s3_key: Mapped[str] = mapped_column(Text, unique=True)
    s3_upload_id: Mapped[str | None] = mapped_column(Text)
    upload_status: Mapped[str] = mapped_column(Text, server_default="uploading")
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    file_name: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))


class Claim(_Stamps, Base):
    __tablename__ = "claims"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"))
    radiologist_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release_reason: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default="true")


class ReportTemplate(_Stamps, Base):
    __tablename__ = "report_templates"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(Text, unique=True)
    modality: Mapped[str] = mapped_column(Text)
    body_part: Mapped[str] = mapped_column(Text)
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    active: Mapped[bool] = mapped_column(Boolean, server_default="true")


class Report(_Stamps, Base):
    __tablename__ = "reports"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"), unique=True)
    radiologist_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    template_id: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("report_templates.id"))
    sections: Mapped[dict[str, str]] = mapped_column(JSONB, server_default="{}")
    critical_finding: Mapped[bool] = mapped_column(Boolean, server_default="false")
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_sha256: Mapped[str | None] = mapped_column(Text)
    kms_signature: Mapped[str | None] = mapped_column(Text)  # FR-SEC-12: ECDSA over content_sha256
    kms_key_id: Mapped[str | None] = mapped_column(Text)
    pdf_s3_key: Mapped[str | None] = mapped_column(Text)


class Addendum(_Stamps, Base):
    __tablename__ = "addenda"
    id: Mapped[uuid.UUID] = _pk()
    report_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("reports.id"))
    radiologist_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    content_sha256: Mapped[str] = mapped_column(Text)
    kms_signature: Mapped[str | None] = mapped_column(Text)
    kms_key_id: Mapped[str | None] = mapped_column(Text)
    pdf_s3_key: Mapped[str | None] = mapped_column(Text)


class Message(_Stamps, Base):
    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"))
    sender_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    attachment_file_id: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("case_files.id"))


class Notification(_Stamps, Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("cases.id"))
    channel: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, server_default="")
    body: Mapped[str] = mapped_column(Text, server_default="")
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    provider_message_id: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationPreference(_Stamps, Base):
    __tablename__ = "notification_preferences"
    user_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"), primary_key=True)
    type: Mapped[str] = mapped_column(Text, primary_key=True)
    channels: Mapped[list[str]] = mapped_column(ARRAY(Text))


class Escalation(_Stamps, Base):
    __tablename__ = "escalations"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"))
    level: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notified_user_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uid), server_default="{}")


class Setting(_Stamps, Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)


class WsConnection(_Stamps, Base):
    __tablename__ = "ws_connections"
    connection_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("users.id"))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = _pk()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(Text)
    case_id: Mapped[uuid.UUID | None] = mapped_column(Uid, ForeignKey("cases.id"))
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Translation(_Stamps, Base):
    """FR-WEB-11: a machine translation stored beside its original (Amharic <-> English)."""

    __tablename__ = "translations"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(Uid, ForeignKey("cases.id"))
    source_type: Mapped[str] = mapped_column(Text)
    source_id: Mapped[uuid.UUID] = mapped_column(Uid)
    field: Mapped[str] = mapped_column(Text)
    source_hash: Mapped[str] = mapped_column(Text)
    target_lang: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
