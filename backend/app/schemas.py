"""Request/response models (Pydantic v2). Strict limits on every field: bad input is a 422,
never a crash (CLAUDE.md)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.services.coverage import valid_timezone

Str200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text5k = Annotated[str, StringConstraints(max_length=5000)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+[1-9][0-9]{7,14}$")]
Modality = Literal["CR", "DX", "CT", "MR", "US", "MG", "OT"]
Priority = Literal["emergency", "urgent", "routine"]
SelfRole = Literal["patient", "physician", "radiologist"]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _tz(v: str) -> str:
    if not valid_timezone(v):
        raise ValueError("unknown time zone")
    return v


# ---------------------------------------------------------------- me


class OnboardingIn(BaseModel):
    full_name: Str200
    phone: Phone | None = None
    role: SelfRole
    timezone: str = "UTC"
    _v_tz = field_validator("timezone")(_tz)


class MeUpdate(BaseModel):
    full_name: Str200 | None = None
    phone: Phone | None = None
    timezone: str | None = None
    language: Literal["en", "am"] | None = None  # FR-WEB-10

    @field_validator("timezone")
    @classmethod
    def _check(cls, v: str | None) -> str | None:
        return _tz(v) if v is not None else v


class UserOut(Out):
    id: uuid.UUID
    email: str
    phone: str | None
    full_name: str
    role: str
    status: str
    timezone: str
    language: str = "en"
    created_at: datetime


class MeOut(UserOut):
    radiologist: RadiologistProfileOut | None = None
    shared: bool = False  # a shared demo account: password, two-factor and profile are locked


class AdminCreateIn(BaseModel):
    email: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    ]
    full_name: Str200
    phone: Phone | None = None
    timezone: str = "Africa/Addis_Ababa"
    _v_tz = field_validator("timezone")(_tz)


# ---------------------------------------------------------------- radiologists


class RadiologistProfileIn(BaseModel):
    country: Literal["ET", "US"]
    subspecialties: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    ] = Field(default_factory=list, max_length=20)
    modalities: list[Modality] = Field(default_factory=list, max_length=7)
    escalation_opt_in: bool = False


class RadiologistProfileOut(Out):
    country: str
    subspecialties: list[str]
    modalities: list[str]
    verification_status: str
    rejection_reason: str | None
    available_now: bool | None
    escalation_opt_in: bool
    verified_at: datetime | None


CredentialKind = Literal["license", "qualification", "cv"]


class LicenseIn(BaseModel):
    """FR-VER-01: a practicing license, a qualification (degree, specialty certificate, MSc,
    PhD) or a CV, each with its scan."""

    kind: CredentialKind = "license"
    title: Str200 | None = None
    license_number: Str200 | None = None
    issuing_authority: Str200 | None = None
    country: Literal["ET", "US"] | None = None  # radiologists work in Ethiopia or the United States
    expires_on: date | None = None
    file_name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    content_type: Literal["application/pdf", "image/jpeg", "image/png"]
    size_bytes: int = Field(gt=0, le=20 * 1024 * 1024)

    @model_validator(mode="after")
    def _fields_for_kind(self) -> LicenseIn:
        need = {
            "license": ("license_number", "issuing_authority", "country", "expires_on"),
            "qualification": ("title", "issuing_authority"),
            "cv": (),
        }[self.kind]
        missing = [f for f in need if getattr(self, f) is None]
        if missing:
            raise ValueError(f"{', '.join(missing)} required for a {self.kind}")
        return self


class LicenseOut(Out):
    id: uuid.UUID
    kind: str = "license"
    title: str | None = None
    license_number: str | None
    issuing_authority: str | None
    country: str | None
    expires_on: date | None
    has_document: bool = False
    verified_at: datetime | None = None
    declined_at: datetime | None = None
    declined_reason: str | None = None


class WindowIn(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_local: time
    end_local: time

    @model_validator(mode="after")
    def _non_empty(self) -> WindowIn:
        if self.start_local == self.end_local:
            raise ValueError("start and end must differ")
        return self


class DateRangeIn(BaseModel):
    date_from: date
    date_to: date

    @model_validator(mode="after")
    def _order(self) -> DateRangeIn:
        if self.date_from > self.date_to:
            raise ValueError("date_from must be on or before date_to")
        return self


class AvailabilityIn(BaseModel):
    timezone: str
    windows: list[WindowIn] = Field(default_factory=list, max_length=50)
    unavailable: list[DateRangeIn] = Field(default_factory=list, max_length=100)
    _v_tz = field_validator("timezone")(_tz)


class AvailableNowIn(BaseModel):
    available: bool | None  # None = follow the schedule


# ---------------------------------------------------------------- cases


class CaseIn(BaseModel):
    patient_name: Str200
    patient_sex: Literal["F", "M", "O", "U"]
    patient_dob: date | None = None
    modality: Modality
    body_part: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    subspecialty: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    clinical_history: Text5k = ""
    clinical_question: Annotated[str, StringConstraints(max_length=1000)] = ""
    priority: Priority
    referring_physician_email: str | None = None

    @field_validator("patient_dob")
    @classmethod
    def _dob(cls, v: date | None) -> date | None:
        if v is not None and (v > date.today() or v.year < 1890):
            raise ValueError("date of birth is not plausible")
        return v


class UploadStartIn(BaseModel):
    file_name: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    content_type: Annotated[str, StringConstraints(max_length=100)]
    size_bytes: int = Field(gt=0, le=2 * 1024**3)
    kind: Literal["dicom_upload", "image", "document", "message_attachment"]


class UploadStartOut(BaseModel):
    file_id: uuid.UUID
    upload_id: str
    part_size: int
    part_count: int
    parts: dict[int, str]


class UploadPartsIn(BaseModel):
    part_numbers: list[int] = Field(min_length=1, max_length=100)


class UploadStatusOut(BaseModel):
    file_id: uuid.UUID
    uploaded_parts: list[int]
    parts: dict[int, str]


class CaseFileOut(Out):
    id: uuid.UUID
    kind: str
    file_name: str
    mime_type: str
    size_bytes: int
    upload_status: str
    rejection_reason: str | None
    created_at: datetime


class CaseStudyOut(Out):
    id: uuid.UUID
    study_instance_uid: str
    image_set_id: str | None
    series_count: int
    instance_count: int
    ingest_status: str
    ingest_error: str | None


class HistoryOut(Out):
    from_status: str | None
    to_status: str
    reason: str | None
    created_at: datetime


class CaseSummaryOut(Out):
    id: uuid.UUID
    case_number: str
    patient_name: str
    modality: str
    body_part: str
    priority: str
    status: str
    created_at: datetime
    submitted_at: datetime | None
    reported_at: datetime | None
    target_due_at: datetime | None


class CaseOut(CaseSummaryOut):
    patient_sex: str
    patient_dob: date | None
    subspecialty: str | None
    clinical_history: str
    clinical_question: str
    submitter_id: uuid.UUID
    referring_physician_id: uuid.UUID | None
    queued_at: datetime | None
    cancelled_at: datetime | None
    studies: list[CaseStudyOut] = []
    files: list[CaseFileOut] = []
    history: list[HistoryOut] = []
    my_relations: list[str] = []
    claim: ClaimOut | None = None
    translations: dict[str, dict[str, str]] = {}  # FR-WEB-11: field -> {"lang", "text"}
    report: ReportOut | None = None


class ReasonIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class ReassignIn(ReasonIn):
    radiologist_id: uuid.UUID


class ClaimOut(Out):
    id: uuid.UUID
    case_id: uuid.UUID
    radiologist_id: uuid.UUID
    claimed_at: datetime
    expires_at: datetime
    active: bool


# ---------------------------------------------------------------- reports


class TemplateOut(Out):
    id: uuid.UUID
    name: str
    modality: str
    body_part: str
    sections: list[dict[str, Any]]
    active: bool


class TemplateIn(BaseModel):
    name: Str200
    modality: Modality
    body_part: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    sections: list[dict[str, str]] = Field(min_length=1, max_length=12)
    active: bool = True


class ReportCreateIn(BaseModel):
    template_id: uuid.UUID | None = None


class ReportUpdateIn(BaseModel):
    sections: dict[str, Annotated[str, StringConstraints(max_length=20000)]] = Field(max_length=12)
    critical_finding: bool = False


class SignIn(BaseModel):
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    totp_code: Annotated[str, StringConstraints(pattern=r"^\d{6}$")] | None = None


class AddendumIn(SignIn):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


class AddendumOut(Out):
    id: uuid.UUID
    text: str
    signed_at: datetime
    content_sha256: str
    radiologist_id: uuid.UUID
    translations: dict[str, dict[str, str]] = {}  # FR-WEB-11: field -> {"lang", "text"}


class ReportOut(Out):
    id: uuid.UUID
    case_id: uuid.UUID
    radiologist_id: uuid.UUID
    template_id: uuid.UUID | None
    sections: dict[str, str]
    critical_finding: bool
    status: str
    signed_at: datetime | None
    content_sha256: str | None
    has_pdf: bool = False
    integrity_ok: bool = True
    addenda: list[AddendumOut] = []
    radiologist: dict[str, Any] | None = None
    translations: dict[str, dict[str, str]] = {}  # FR-WEB-11: field -> {"lang", "text"}


# ---------------------------------------------------------------- messages / notifications


class MessageIn(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    attachment_file_id: uuid.UUID | None = None


class MessageOut(Out):
    id: uuid.UUID
    case_id: uuid.UUID
    sender_id: uuid.UUID
    sender_name: str = ""
    sender_role: str = ""
    body: str
    attachment_file_id: uuid.UUID | None
    translations: dict[str, dict[str, str]] = {}  # FR-WEB-11: field -> {"lang", "text"}
    attachment_name: str | None = None
    attachment_mime: str | None = None
    created_at: datetime


class NotificationOut(Out):
    id: uuid.UUID
    case_id: uuid.UUID | None
    channel: str
    type: str
    title: str
    body: str
    status: str
    created_at: datetime
    read_at: datetime | None


class PreferencesIn(BaseModel):
    preferences: dict[
        Annotated[str, StringConstraints(max_length=60)], list[Literal["email", "sms", "in_app"]]
    ] = Field(max_length=30)


class SettingsIn(BaseModel):
    values: dict[str, Any] = Field(max_length=20)


MeOut.model_rebuild()
CaseOut.model_rebuild()
